"""Consolidate messy regional sales files into one formatted Excel report.

Usage:
    python build_report.py --input data/raw --output output/sales_report.xlsx
"""

import argparse
from pathlib import Path

import pandas as pd
from openpyxl import load_workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

# Every spelling a client has used for each field, lower-cased.
ALIASES = {
    "date": ["date", "order date", "order_date"],
    "customer": ["customer", "client", "customer name"],
    "product": ["product", "item", "product_name"],
    "qty": ["qty", "quantity", "units"],
    "unit_price": ["unit price", "price", "price (gbp)", "unit_price"],
}
ALIAS_LOOKUP = {alias: field for field, names in ALIASES.items() for alias in names}

HEADER_FILL = PatternFill("solid", fgColor="1F3A5F")
HEADER_FONT = Font(bold=True, color="FFFFFF")
GBP = '£#,##0.00'


def read_any(path: Path) -> pd.DataFrame:
    """Read CSV/Excel and find the real header row even if a title sits above it."""
    raw = (pd.read_csv(path, header=None, dtype=str) if path.suffix == ".csv"
           else pd.read_excel(path, header=None, dtype=str))
    for i, row in raw.iterrows():
        cells = {str(v).strip().lower() for v in row if pd.notna(v)}
        if len(cells & ALIAS_LOOKUP.keys()) >= 3:
            df = raw.iloc[i + 1:].copy()
            df.columns = [str(c).strip().lower() for c in raw.iloc[i]]
            return df
    raise ValueError(f"{path.name}: could not find a header row")


def parse_dates(s: pd.Series) -> pd.Series:
    """ISO dates (2026-09-12) first, then UK day-first dates (12/09/2026).

    Parsing everything with dayfirst=True would silently turn ISO
    2026-09-12 into 9 December, so the two formats are handled separately.
    """
    iso = pd.to_datetime(s, format="ISO8601", errors="coerce")
    uk = pd.to_datetime(s[iso.isna()], format="%d/%m/%Y", errors="coerce")
    return iso.fillna(uk)


def canonical_names(s: pd.Series) -> pd.Series:
    """Map case variants ('BEARING 6204', 'bearing 6204') to the most common spelling."""
    key = s.str.lower()
    best = s.groupby(key).agg(lambda v: v.value_counts().idxmax())
    return key.map(best)


def standardise(df: pd.DataFrame, region: str, log: list) -> pd.DataFrame:
    unknown = [c for c in df.columns if c not in ALIAS_LOOKUP]
    if unknown:
        log.append((region, "Ignored unknown columns", ", ".join(unknown)))
    df = df.rename(columns=ALIAS_LOOKUP)[list(ALIASES)]

    before = len(df)
    df = df.dropna(how="all")
    if before - len(df):
        log.append((region, "Removed blank rows", before - len(df)))

    df["date"] = parse_dates(df["date"])
    df["customer"] = df["customer"].str.strip()
    df["product"] = df["product"].str.strip().str.replace(r"\s+", " ", regex=True)
    df["unit_price"] = pd.to_numeric(
        df["unit_price"].astype(str).str.replace(r"[£,\s]", "", regex=True), errors="coerce")
    df["qty"] = pd.to_numeric(df["qty"], errors="coerce")

    bad = df[["date", "qty", "unit_price"]].isna().any(axis=1)
    if bad.any():
        log.append((region, "Dropped rows with missing date/qty/price", int(bad.sum())))
    df = df[~bad]

    dupes = df.duplicated()
    if dupes.any():
        log.append((region, "Removed duplicate rows", int(dupes.sum())))
    df = df[~dupes].copy()

    df["qty"] = df["qty"].astype(int)
    df["region"] = region
    df["revenue"] = (df["qty"] * df["unit_price"]).round(2)
    return df


def style_sheet(ws, money_cols=(), date_cols=()):
    for cell in ws[1]:
        cell.fill, cell.font = HEADER_FILL, HEADER_FONT
        cell.alignment = Alignment(horizontal="center")
    for col in ws.iter_cols(min_row=1, max_row=ws.max_row):
        width = max(len(str(c.value)) if c.value is not None else 0 for c in col)
        ws.column_dimensions[col[0].column_letter].width = min(max(width + 2, 10), 40)
        header = col[0].value
        for c in col[1:]:
            if header in money_cols:
                c.number_format = GBP
            elif header in date_cols:
                c.number_format = "yyyy-mm-dd"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions


def build(input_dir: Path, output: Path) -> tuple[pd.DataFrame, list]:
    """Clean every file in input_dir and write the report.

    Returns the clean data and the data-quality log. Files whose header
    cannot be recognised are skipped and noted in the log.
    """
    log, frames = [], []
    files = sorted(p for p in input_dir.iterdir() if p.suffix.lower() in {".csv", ".xlsx"})
    for path in files:
        region = path.stem.split("_")[0].title()
        try:
            frames.append(standardise(read_any(path), region, log))
        except (ValueError, KeyError) as e:
            log.append((region, "Skipped file", str(e)))
            continue
        log.append((region, "Rows loaded", len(frames[-1])))
    if not frames:
        raise ValueError("None of the files could be read. Check the column names.")
    data = pd.concat(frames, ignore_index=True).sort_values("date")
    variants = data["product"].nunique()
    data["product"] = canonical_names(data["product"])
    log.append(("All", "Merged product name spellings",
                f"{variants} variants -> {data['product'].nunique()} products"))

    monthly = (data.groupby(data["date"].dt.to_period("M"))["revenue"].sum()
               .rename_axis("month").reset_index())
    monthly["month"] = monthly["month"].dt.strftime("%Y-%m")
    by_region = (data.pivot_table(index="region", values=["revenue", "qty"], aggfunc="sum")
                 .reset_index()[["region", "qty", "revenue"]])
    by_product = (data.groupby("product").agg(orders=("revenue", "size"), qty=("qty", "sum"),
                                              revenue=("revenue", "sum"))
                  .sort_values("revenue", ascending=False).reset_index())
    kpis = pd.DataFrame({
        "metric": ["Total revenue", "Orders", "Units sold", "Average order value",
                   "Top product", "Top customer"],
        "value": [round(data["revenue"].sum(), 2), len(data), int(data["qty"].sum()),
                  round(data["revenue"].mean(), 2), by_product.iloc[0]["product"],
                  data.groupby("customer")["revenue"].sum().idxmax()],
    })

    output.parent.mkdir(parents=True, exist_ok=True)
    with pd.ExcelWriter(output, engine="openpyxl") as xw:
        kpis.to_excel(xw, sheet_name="Summary", index=False)
        monthly.to_excel(xw, sheet_name="Summary", index=False, startcol=3)
        by_region.to_excel(xw, sheet_name="By Region", index=False)
        by_product.to_excel(xw, sheet_name="By Product", index=False)
        data[["date", "region", "customer", "product", "qty", "unit_price", "revenue"]].to_excel(
            xw, sheet_name="Clean Data", index=False)
        pd.DataFrame(log, columns=["region", "check", "result"]).to_excel(
            xw, sheet_name="Data Quality", index=False)

    wb = load_workbook(output)
    style_sheet(wb["Summary"], money_cols={"revenue"})
    for name in ("By Region", "By Product"):
        style_sheet(wb[name], money_cols={"revenue"})
    style_sheet(wb["Clean Data"], money_cols={"unit_price", "revenue"}, date_cols={"date"})
    style_sheet(wb["Data Quality"])

    ws = wb["Summary"]
    for row in (2, 5):  # money KPIs
        ws.cell(row=row, column=2).number_format = GBP
    ws.auto_filter.ref = None

    n = len(monthly)
    line = LineChart()
    line.title, line.y_axis.title, line.height, line.width = "Monthly revenue", "£", 8, 18
    line.add_data(Reference(ws, min_col=5, min_row=1, max_row=n + 1), titles_from_data=True)
    line.set_categories(Reference(ws, min_col=4, min_row=2, max_row=n + 1))
    ws.add_chart(line, "G2")

    wr = wb["By Region"]
    bar = BarChart()
    bar.title, bar.height, bar.width = "Revenue by region", 7, 12
    bar.add_data(Reference(wr, min_col=3, min_row=1, max_row=len(by_region) + 1),
                 titles_from_data=True)
    bar.set_categories(Reference(wr, min_col=1, min_row=2, max_row=len(by_region) + 1))
    wr.add_chart(bar, "F2")

    wp = wb["By Product"]
    pbar = BarChart()
    pbar.type, pbar.title, pbar.height, pbar.width = "bar", "Revenue by product", 8, 14
    pbar.add_data(Reference(wp, min_col=4, min_row=1, max_row=len(by_product) + 1),
                  titles_from_data=True)
    pbar.set_categories(Reference(wp, min_col=1, min_row=2, max_row=len(by_product) + 1))
    wp.add_chart(pbar, "G2")

    wb.save(output)
    return data, log


def main() -> None:
    here = Path(__file__).parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", type=Path, default=here / "data" / "raw")
    ap.add_argument("--output", type=Path, default=here / "output" / "sales_report.xlsx")
    args = ap.parse_args()
    _, log = build(args.input, args.output)
    for region, check, result in log:
        print(f"  [{region}] {check}: {result}")
    print(f"Report written to {args.output}")


if __name__ == "__main__":
    main()
