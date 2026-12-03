"""Quote calculations, locale formatting, and PDF / Excel export."""

from __future__ import annotations

import io
import re
from datetime import date
from pathlib import Path
from xml.sax.saxutils import escape

import pandas as pd

from i18n import t

# code: (symbol, decimals)
CURRENCIES = {
    "GBP": ("£", 2), "EUR": ("€", 2), "USD": ("$", 2), "CNY": ("¥", 2), "JPY": ("¥", 0),
    "KRW": ("KRW", 0), "CHF": ("CHF", 2), "HKD": ("HK$", 2), "AUD": ("A$", 2),
    "CAD": ("C$", 2), "SGD": ("S$", 2),
}
# Languages that write "1.234,56 €" rather than "€1,234.56".
_THOUSANDS = {"de": ".", "es": ".", "fr": " "}
_DECIMAL = {"de": ",", "es": ",", "fr": ","}
_SYMBOL_AFTER = {"de", "es", "fr"}

ITEM_COLS = ["sku", "desc", "qty", "unit", "price", "disc", "tax"]


# ---------------------------------------------------------------- formatting
def fmt_num(x: float, lang: str, dec: int) -> str:
    s = f"{abs(x):,.{dec}f}"
    s = s.replace(",", "\0").replace(".", _DECIMAL.get(lang, ".")).replace("\0", _THOUSANDS.get(lang, ","))
    return ("-" if x < 0 else "") + s


def fmt_money(x: float, currency: str, lang: str) -> str:
    sym, dec = CURRENCIES[currency]
    sign, num = ("-" if round(x, dec) < 0 else ""), fmt_num(abs(x), lang, dec)
    if lang in _SYMBOL_AFTER:
        return f"{sign}{num} {sym}"
    return f"{sign}{sym} {num}" if sym.isalpha() else f"{sign}{sym}{num}"


def fmt_pct(x: float, lang: str) -> str:
    """5 -> '5', 7.5 -> '7.5' / '7,5'."""
    s = f"{x:g}"
    return s.replace(".", _DECIMAL.get(lang, "."))


def fmt_date(d: date, lang: str) -> str:
    if lang in ("zh", "ja"):
        return f"{d.year}年{d.month}月{d.day}日"
    if lang == "ko":
        return f"{d.year}년 {d.month}월 {d.day}일"
    if lang == "de":
        return d.strftime("%d.%m.%Y")
    return d.strftime("%d/%m/%Y")


# --------------------------------------------------------------- calculation
def clean_items(df: pd.DataFrame, default_tax: float, default_unit: str) -> pd.DataFrame:
    """Fill blanks and drop empty rows so the totals never crash on user input."""
    df = df.reindex(columns=ITEM_COLS).copy()
    for c in ("sku", "desc", "unit"):
        df[c] = df[c].fillna("").astype(str).str.strip()
    for c in ("qty", "price", "disc"):
        df[c] = pd.to_numeric(df[c], errors="coerce").fillna(0.0)
    df["tax"] = pd.to_numeric(df["tax"], errors="coerce").fillna(default_tax)
    df["disc"] = df["disc"].clip(0, 100)
    df["tax"] = df["tax"].clip(0, 100)
    df.loc[df["unit"] == "", "unit"] = default_unit
    keep = (df["desc"] != "") | (df["sku"] != "") | (df["qty"] * df["price"] != 0)
    return df[keep].reset_index(drop=True)


def compute(items: pd.DataFrame, overall_disc: float, shipping: float, ship_tax: float,
            incl_tax: bool, dec: int) -> dict:
    """Line amounts and totals. Amounts are in the same basis the prices were entered in."""
    items = items.copy()
    items["amount"] = (items["qty"] * items["price"] * (1 - items["disc"] / 100)).round(dec)
    items_total = round(float(items["amount"].sum()), dec)
    discount = round(items_total * overall_disc / 100, dec)
    factor = 1 - overall_disc / 100

    bases: dict[float, float] = {}
    for rate, amt in zip(items["tax"], items["amount"]):
        bases[float(rate)] = bases.get(float(rate), 0.0) + amt * factor
    if shipping:
        bases[float(ship_tax)] = bases.get(float(ship_tax), 0.0) + shipping

    taxes = {}
    for rate, base in sorted(bases.items()):
        if rate <= 0:
            continue
        tax = base - base / (1 + rate / 100) if incl_tax else base * rate / 100
        taxes[rate] = round(tax, dec)
    tax_sum = round(sum(taxes.values()), dec)

    gross_or_net = round(items_total - discount + shipping, dec)
    if incl_tax:
        total, net = gross_or_net, round(gross_or_net - tax_sum, dec)
    else:
        net, total = gross_or_net, round(gross_or_net + tax_sum, dec)
    return {"lines": items, "items_total": items_total, "discount": discount,
            "shipping": round(shipping, dec), "net": net, "taxes": taxes, "total": total}


def summary_rows(q: dict, lang: str) -> list[tuple[str, float, bool]]:
    """(label, amount, is_total) rows shared by the app, PDF and Excel."""
    c = q["calc"]
    rows = [(t("doc_items_total", lang), c["items_total"], False)]
    if c["discount"]:
        rows.append((t("doc_discount", lang, p=fmt_pct(q["overall_disc"], lang)), -c["discount"], False))
    if c["shipping"]:
        rows.append((t("doc_shipping", lang), c["shipping"], False))
    if q["incl_tax"]:
        rows.append((t("doc_total", lang), c["total"], True))
        rows += [(t("doc_incl_tax", lang, r=fmt_pct(r, lang)), v, False) for r, v in c["taxes"].items()]
    else:
        if c["taxes"]:
            rows.append((t("doc_net", lang), c["net"], False))
        rows += [(t("doc_tax", lang, r=fmt_pct(r, lang)), v, False) for r, v in c["taxes"].items()]
        rows.append((t("doc_total", lang), c["total"], True))
    return rows


# ----------------------------------------------------------------- catalogue
_CAT_ALIASES = {
    "sku": ["sku", "code", "item code", "product code", "part no", "part no.", "part number",
            "ref", "reference", "编号", "型号", "货号", "料号", "artikelnummer", "art.-nr.",
            "品番", "型番", "référence", "réf.", "código", "품번"],
    "desc": ["description", "desc", "product", "item", "name", "product name", "产品", "品名",
             "名称", "产品名称", "描述", "bezeichnung", "beschreibung", "produkt", "商品名",
             "désignation", "produit", "descripción", "producto", "품명", "상품명"],
    "unit": ["unit", "uom", "单位", "einheit", "単位", "unité", "unidad", "단위"],
    "price": ["price", "unit price", "unit_price", "rate", "单价", "价格", "preis",
              "einzelpreis", "単価", "価格", "prix", "prix unitaire", "precio",
              "precio unitario", "단가", "가격"],
}
_CAT_LOOKUP = {a: k for k, names in _CAT_ALIASES.items() for a in names}


def read_catalogue(name: str, data: bytes) -> pd.DataFrame:
    """Read a CSV/Excel price list with any common column names, in several languages."""
    buf = io.BytesIO(data)
    raw = (pd.read_csv(buf, header=None, dtype=str, encoding_errors="replace")
           if name.lower().endswith(".csv") else pd.read_excel(buf, header=None, dtype=str))
    for i, row in raw.head(20).iterrows():
        cols = [_CAT_LOOKUP.get(str(v).strip().lower()) for v in row]
        if "desc" in cols and "price" in cols:
            df = raw.iloc[i + 1:].copy()
            df.columns = [c or f"_x{j}" for j, c in enumerate(cols)]
            df = df.loc[:, ~df.columns.duplicated()]
            out = pd.DataFrame({
                "sku": df.get("sku", pd.Series("", index=df.index)),
                "desc": df["desc"],
                "unit": df.get("unit", pd.Series("", index=df.index)),
                "price": pd.to_numeric(df["price"].astype(str).str.replace(r"[^\d.\-]", "", regex=True),
                                       errors="coerce"),
            })
            out = out.dropna(subset=["desc", "price"])
            out[["sku", "unit"]] = out[["sku", "unit"]].fillna("")
            if len(out):
                return out.reset_index(drop=True)
    raise ValueError("no description/price columns")


# ----------------------------------------------------------------------- PDF
_CID = {"zh": "STSong-Light", "ja": "HeiseiKakuGo-W5", "ko": "HYGothic-Medium"}
_HANGUL = re.compile(r"[ᄀ-ᇿ㄰-㆏가-힯]")
_KANA = re.compile(r"[぀-ヿㇰ-ㇿｦ-ﾟ]")


def _needs_cid(ch: str) -> bool:
    try:
        ch.encode("cp1252")
        return False
    except UnicodeEncodeError:
        return True


# A TrueType font covering Chinese, Japanese and Korean, embedded in the PDF so it
# renders in every viewer. On Streamlit Cloud it comes from packages.txt
# (fonts-wqy-zenhei); on a Mac the system Arial Unicode is used.
_FONT_CANDIDATES = [
    *sorted(str(p) for p in (Path(__file__).parent / "fonts").glob("*.tt[fc]")),
    "/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc",
    "/usr/share/fonts/wqy-zenhei/wqy-zenhei.ttc",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "C:/Windows/Fonts/msyh.ttc",
]
_embedded_font: str | None = None


def _register_fonts() -> None:
    """Register the embeddable CJK font once; fall back to built-in CID fonts."""
    global _embedded_font
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    if "CJK" in pdfmetrics.getRegisteredFontNames() or _embedded_font == "":
        return
    for path in _FONT_CANDIDATES:
        if Path(path).exists():
            try:
                pdfmetrics.registerFont(TTFont("CJK", path, subfontIndex=0))
                _embedded_font = "CJK"
                return
            except Exception:
                continue
    _embedded_font = ""
    for f in _CID.values():
        if f not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(UnicodeCIDFont(f))


def _cid_font(run: str, lang: str) -> str:
    if _embedded_font:
        return _embedded_font
    if _HANGUL.search(run):
        return _CID["ko"]
    if _KANA.search(run) or lang == "ja":
        return _CID["ja"]
    return _CID["zh"]


def rich(text: str, lang: str) -> str:
    """Escape text for a reportlab Paragraph, switching to an Asian font for CJK runs.

    Helvetica covers Western European text (é, ß, €, £). Anything outside it is
    wrapped in a built-in CID font, so no font files need to ship with the app.
    """
    out, run, run_cid = [], "", None
    for ch in str(text):
        if ch == "\n":
            if run:
                out.append(_wrap(run, run_cid, lang))
                run, run_cid = "", None
            out.append("<br/>")
            continue
        cid = _needs_cid(ch)
        if run and cid != run_cid:
            out.append(_wrap(run, run_cid, lang))
            run = ""
        run_cid = cid
        run += ch
    if run:
        out.append(_wrap(run, run_cid, lang))
    return "".join(out)


def _wrap(run: str, cid: bool, lang: str) -> str:
    return f'<font name="{_cid_font(run, lang)}">{escape(run)}</font>' if cid else escape(run)


def build_pdf(q: dict) -> bytes:
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import mm
    from reportlab.platypus import (Image, KeepTogether, Paragraph, SimpleDocTemplate,
                                    Spacer, Table, TableStyle)

    _register_fonts()
    lang, cur = q["doc_lang"], q["currency"]
    wrap = "CJK" if lang in ("zh", "ja", "ko") else None
    navy = colors.HexColor("#1F3A5F")
    grey = colors.HexColor("#6B7280")
    light = colors.HexColor("#F3F5F8")

    def style(name, size=9, bold=False, color=colors.black, align=0, lead=None):
        return ParagraphStyle(name, fontName="Helvetica-Bold" if bold else "Helvetica",
                              fontSize=size, leading=lead or size * 1.35, textColor=color,
                              alignment=align, wordWrap=wrap)

    body, small = style("body"), style("small", 8, color=grey)
    bold, head = style("bold", bold=True), style("head", 7.5, bold=True, color=colors.white)
    right, right_b = style("r", align=TA_RIGHT), style("rb", bold=True, align=TA_RIGHT)
    head_r = style("hr", 7.5, bold=True, color=colors.white, align=TA_RIGHT)
    title = style("title", 22, bold=True, color=navy, align=TA_RIGHT, lead=26)
    P = lambda s, st=body: Paragraph(rich(s, lang), st)  # noqa: E731

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm,
                            topMargin=16 * mm, bottomMargin=18 * mm,
                            title=f"{t('doc_title', lang)} {q['quote_no']}",
                            author=q["seller"].get("name", ""))
    width = A4[0] - 36 * mm
    story = []

    # Header: logo + seller on the left, title + quote meta on the right.
    s = q["seller"]
    seller_lines = [f"<b>{rich(s['name'], lang)}</b>"] if s.get("name") else []
    seller_lines += [rich(s[k], lang) for k in ("address",) if s.get(k)]
    contact = " · ".join(s[k] for k in ("phone", "email") if s.get(k))
    if contact:
        seller_lines.append(rich(contact, lang))
    if s.get("tax_id"):
        seller_lines.append(rich(f"{t('tax_id', lang)}: {s['tax_id']}", lang))
    left = []
    if q.get("logo"):
        img = Image(io.BytesIO(q["logo"]))
        ratio = min(45 * mm / img.imageWidth, 18 * mm / img.imageHeight)
        img.drawWidth, img.drawHeight = img.imageWidth * ratio, img.imageHeight * ratio
        img.hAlign = "LEFT"
        left += [img, Spacer(1, 3 * mm)]
    left.append(Paragraph("<br/>".join(seller_lines), style("seller", 8.5, color=colors.HexColor("#374151"))))

    meta = [(t("quote_no", lang), q["quote_no"]), (t("quote_date", lang), fmt_date(q["quote_date"], lang)),
            (t("valid_until", lang), fmt_date(q["valid_until"], lang))]
    if q.get("reference"):
        meta.append((t("reference", lang), q["reference"]))
    meta_tbl = Table([[P(k, small), P(v, right)] for k, v in meta], colWidths=[32 * mm, 48 * mm])
    meta_tbl.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"),
                                  ("TOPPADDING", (0, 0), (-1, -1), 1), ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                                  ("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    right_col = [Paragraph(rich(t("doc_title", lang), lang), title), Spacer(1, 4 * mm), meta_tbl]
    header = Table([[left, right_col]], colWidths=[width - 82 * mm, 82 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0),
                                ("RIGHTPADDING", (0, 0), (-1, -1), 0)]))
    story += [header, Spacer(1, 8 * mm)]

    # Customer block.
    c = q["customer"]
    cust = [f"<b>{rich(c['company'], lang)}</b>"] if c.get("company") else []
    if c.get("contact"):
        cust.append(rich(f"{t('doc_attn', lang)} {c['contact']}", lang))
    cust += [rich(c[k], lang) for k in ("address", "email", "phone") if c.get(k)]
    if cust:
        box = Table([[Paragraph(rich(t("doc_to", lang), lang), small)],
                     [Paragraph("<br/>".join(cust), body)]], colWidths=[width * 0.55])
        box.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), light),
                                 ("LEFTPADDING", (0, 0), (-1, -1), 8), ("RIGHTPADDING", (0, 0), (-1, -1), 8),
                                 ("TOPPADDING", (0, 0), (0, 0), 6), ("BOTTOMPADDING", (0, -1), (-1, -1), 8)]))
        box.hAlign = "LEFT"
        story += [box, Spacer(1, 7 * mm)]

    # Line items.
    lines = q["calc"]["lines"]
    show_sku = (lines["sku"] != "").any()
    show_disc = (lines["disc"] != 0).any()
    show_tax = lines["tax"].nunique() > 1
    _, dec = CURRENCIES[cur]
    cols = [("col_no", 11, head, lambda i, r: P(str(i), body))]
    if show_sku:
        cols.append(("col_sku", 24, head, lambda i, r: P(r.sku, small)))
    cols.append(("col_desc", None, head, lambda i, r: P(r.desc)))
    cols += [("col_qty", 16, head_r, lambda i, r: P(fmt_pct(r.qty, lang), right)),
             ("col_unit", 16, head, lambda i, r: P(r.unit))]
    cols.append(("col_price", 25, head_r, lambda i, r: P(fmt_money(r.price, cur, lang), right)))
    if show_disc:
        cols.append(("col_disc", 18, head_r, lambda i, r: P(fmt_pct(r.disc, lang) if r.disc else "", right)))
    if show_tax:
        cols.append(("col_tax", 14, head_r, lambda i, r: P(fmt_pct(r.tax, lang), right)))
    cols.append(("col_amount", 28, head_r, lambda i, r: P(fmt_money(r.amount, cur, lang), right)))
    fixed = sum(w for _, w, _, _ in cols if w) * mm
    widths = [w * mm if w else width - fixed for _, w, _, _ in cols]
    rows = [[Paragraph(rich(t(k, lang), lang), st) for k, _, st, _ in cols]]
    rows += [[fn(i, r) for _, _, _, fn in cols] for i, r in enumerate(lines.itertuples(), 1)]
    items_tbl = Table(rows, colWidths=widths, repeatRows=1)
    items_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), navy),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, light]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, -1), (-1, -1), 0.6, navy),
        ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story += [items_tbl, Spacer(1, 4 * mm)]

    # Totals.
    srows = summary_rows(q, lang)
    tot = Table([[P(lbl, right_b if is_total else right), P(fmt_money(v, cur, lang), right_b if is_total else right)]
                 for lbl, v, is_total in srows], colWidths=[50 * mm, 32 * mm])
    total_idx = [i for i, (_, _, tt) in enumerate(srows) if tt][0]
    tot.setStyle(TableStyle([
        ("LINEABOVE", (0, total_idx), (-1, total_idx), 0.8, navy),
        ("BACKGROUND", (0, total_idx), (-1, total_idx), light),
        ("TOPPADDING", (0, 0), (-1, -1), 2), ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
    ]))
    tot.hAlign = "RIGHT"
    story += [KeepTogether(tot), Spacer(1, 8 * mm)]

    # Terms, notes, bank details.
    blocks = [(t("payment_terms", lang), q.get("payment_terms")), (t("delivery", lang), q.get("delivery")),
              (t("notes", lang), q.get("notes")), (t("bank", lang), s.get("bank"))]
    for label, text in blocks:
        if text:
            story.append(KeepTogether([Paragraph(rich(label, lang), bold), P(text), Spacer(1, 3 * mm)]))
    story += [Spacer(1, 3 * mm),
              P(t("doc_validity", lang, d=fmt_date(q["valid_until"], lang)), small),
              P(t("doc_thanks", lang), small)]

    def footer(canvas, doc_):
        canvas.saveState()
        canvas.setFont("Helvetica", 7.5)
        canvas.setFillColor(grey)
        canvas.drawRightString(A4[0] - 18 * mm, 10 * mm, f"{q['quote_no']}  ·  {doc_.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()


# --------------------------------------------------------------------- Excel
def _excel_money_format(currency: str, lang: str) -> str:
    sym, dec = CURRENCIES[currency]
    num = "#,##0" + ("." + "0" * dec if dec else "")
    return f'{num} "{sym}"' if lang in _SYMBOL_AFTER else f'"{sym}"{num}'


def _excel_pct_format(pct: float) -> str:
    """20 -> '0%', 7.5 -> '0.0%', 8.25 -> '0.00%': never round the shown rate."""
    frac = f"{round(pct, 4):.4f}".rstrip("0").split(".")[1]
    return "0." + "0" * len(frac) + "%" if frac else "0%"


def build_xlsx(q: dict) -> bytes:
    """Excel version with live formulas for line amounts, so the client can tweak it."""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    lang, cur = q["doc_lang"], q["currency"]
    money = _excel_money_format(cur, lang)
    navy, white = "1F3A5F", "FFFFFF"
    wb = Workbook()
    ws = wb.active
    ws.title = t("doc_title", lang)[:31]
    ws.sheet_view.showGridLines = False

    ws["A1"] = t("doc_title", lang)
    ws["A1"].font = Font(size=18, bold=True, color=navy)
    s, c = q["seller"], q["customer"]
    row = 3
    for text in [s.get("name"), s.get("address"), " · ".join(x for x in (s.get("phone"), s.get("email")) if x),
                 f"{t('tax_id', lang)}: {s['tax_id']}" if s.get("tax_id") else ""]:
        if text:
            ws.cell(row=row, column=1, value=text).alignment = Alignment(wrap_text=True, vertical="top")
            row += 1
    meta = [(t("quote_no", lang), q["quote_no"]), (t("quote_date", lang), q["quote_date"]),
            (t("valid_until", lang), q["valid_until"])]
    if q.get("reference"):
        meta.append((t("reference", lang), q["reference"]))
    for i, (k, v) in enumerate(meta):
        ws.cell(row=3 + i, column=6, value=k).font = Font(color="6B7280")
        cell = ws.cell(row=3 + i, column=7, value=v)
        if isinstance(v, date):
            cell.number_format = "yyyy-mm-dd"
        cell.alignment = Alignment(horizontal="right")
    row = max(row, 3 + len(meta)) + 1

    cust = [c.get("company"), f"{t('doc_attn', lang)} {c['contact']}" if c.get("contact") else "",
            c.get("address"), c.get("email"), c.get("phone")]
    cust = [x for x in cust if x]
    if cust:
        ws.cell(row=row, column=1, value=t("doc_to", lang)).font = Font(color="6B7280")
        row += 1
        for x in cust:
            ws.cell(row=row, column=1, value=x)
            row += 1
        row += 1

    headers = ["col_no", "col_sku", "col_desc", "col_qty", "col_unit", "col_price", "col_disc", "col_tax", "col_amount"]
    hdr = row
    for j, k in enumerate(headers, 1):
        cell = ws.cell(row=hdr, column=j, value=t(k, lang))
        cell.font, cell.fill = Font(bold=True, color=white), PatternFill("solid", fgColor=navy)
        cell.alignment = Alignment(horizontal="center")
    lines = q["calc"]["lines"]
    _, dec = CURRENCIES[cur]
    for i, r in enumerate(lines.itertuples(), 1):
        rr = hdr + i
        vals = [i, r.sku, r.desc, r.qty, r.unit, r.price, r.disc / 100, r.tax / 100,
                f"=ROUND(D{rr}*F{rr}*(1-G{rr}),{dec})"]
        for j, v in enumerate(vals, 1):
            ws.cell(row=rr, column=j, value=v)
        ws.cell(row=rr, column=6).number_format = money
        ws.cell(row=rr, column=9).number_format = money
        ws.cell(row=rr, column=7).number_format = _excel_pct_format(r.disc)
        ws.cell(row=rr, column=8).number_format = _excel_pct_format(r.tax)
        ws.cell(row=rr, column=3).alignment = Alignment(wrap_text=True, vertical="top")
    last = hdr + len(lines)
    thin = Side(style="thin", color=navy)
    for j in range(1, 10):
        ws.cell(row=last, column=j).border = Border(bottom=thin)

    # Totals as live formulas, so editing a quantity or price updates everything.
    calc, od = q["calc"], q["overall_disc"] / 100
    amt, rate_rng = f"I{hdr + 1}:I{last}", f"H{hdr + 1}:H{last}"
    row = last + 2
    refs = {}

    def put(label, formula, is_total=False):
        nonlocal row
        ws.cell(row=row, column=8, value=label).alignment = Alignment(horizontal="right")
        cell = ws.cell(row=row, column=9, value=formula)
        cell.number_format = money
        if is_total:
            ws.cell(row=row, column=8).font = cell.font = Font(bold=True)
            cell.border = Border(top=thin)
        row += 1
        return f"I{row - 1}"

    refs["items"] = put(t("doc_items_total", lang), f"=SUM({amt})")
    disc = f"ROUND({refs['items']}*{od},{dec})"
    if calc["discount"]:
        put(t("doc_discount", lang, p=fmt_pct(q["overall_disc"], lang)), f"=-{disc}")
    ship = calc["shipping"]
    if ship:
        refs["ship"] = put(t("doc_shipping", lang), ship)
    sub = f"{refs['items']}-{disc}" + (f"+{refs['ship']}" if ship else "")

    def tax_formula(r):
        base = f"SUMIF({rate_rng},{r / 100},{amt})*(1-{od})"
        if ship and float(q["ship_tax"]) == r:
            base += f"+{refs['ship']}"
        return (f"=ROUND(({base})-({base})/(1+{r / 100}),{dec})" if q["incl_tax"]
                else f"=ROUND(({base})*{r / 100},{dec})")

    rates = list(calc["taxes"])
    if q["incl_tax"]:
        put(t("doc_total", lang), f"={sub}", True)
        for r in rates:
            put(t("doc_incl_tax", lang, r=fmt_pct(r, lang)), tax_formula(r))
    else:
        net = put(t("doc_net", lang), f"={sub}") if rates else None
        tax_refs = [put(t("doc_tax", lang, r=fmt_pct(r, lang)), tax_formula(r)) for r in rates]
        put(t("doc_total", lang), "=" + ("+".join([net] + tax_refs) if rates else sub), True)

    row += 1
    for label, text in [(t("payment_terms", lang), q.get("payment_terms")), (t("delivery", lang), q.get("delivery")),
                        (t("notes", lang), q.get("notes")), (t("bank", lang), s.get("bank"))]:
        if text:
            ws.cell(row=row, column=1, value=label).font = Font(bold=True)
            ws.cell(row=row + 1, column=1, value=text).alignment = Alignment(wrap_text=True, vertical="top")
            ws.merge_cells(start_row=row + 1, start_column=1, end_row=row + 1, end_column=9)
            ws.row_dimensions[row + 1].height = 15 * (text.count("\n") + 1)
            row += 3
    ws.cell(row=row, column=1, value=t("doc_validity", lang, d=fmt_date(q["valid_until"], lang)))

    for j, w in enumerate([6, 14, 42, 9, 8, 14, 9, 9, 16], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.column_dimensions["G"].width = max(ws.column_dimensions["G"].width, 14)
    ws.page_setup.paperSize, ws.page_setup.fitToWidth = ws.PAPERSIZE_A4, 1
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToHeight = 0
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
