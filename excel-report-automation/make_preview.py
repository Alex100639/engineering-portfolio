"""Render a before/after preview image of the report for the README."""

from pathlib import Path

import matplotlib
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

HERE = Path(__file__).parent
NAVY, ACCENT = "#1F3A5F", "#2a6fdb"


def main():
    raw = HERE / "data" / "raw"
    before = [
        ("north_sales.xlsx", pd.read_excel(raw / "north_sales.xlsx", dtype=str).iloc[[0, 3, 5]]),
        ("south_sales.csv", pd.read_csv(raw / "south_sales.csv", dtype=str).iloc[[0, 2, 4]]),
        ("east_sales.xlsx", pd.read_excel(raw / "east_sales.xlsx", dtype=str, header=None).iloc[0:4]),
    ]
    data = pd.read_excel(HERE / "output" / "sales_report.xlsx", sheet_name="Clean Data")

    fig = plt.figure(figsize=(14, 8.6))
    gs = fig.add_gridspec(3, 3, height_ratios=[1.15, 0.35, 1.5], hspace=0.55, wspace=0.3)
    fig.suptitle("Messy regional exports  →  one clean, formatted report",
                 fontsize=15, fontweight="bold", color=NAVY)

    for col, (name, df) in enumerate(before):
        ax = fig.add_subplot(gs[0, col])
        ax.axis("off")
        ax.set_title(f"BEFORE: {name}", fontsize=10, color="#b03a2e", loc="left")
        cells = df.fillna("").astype(str).map(lambda s: s[:16]).values
        header = [str(c)[:14] for c in df.columns] if col < 2 else None
        t = ax.table(cellText=cells, colLabels=header, loc="center", cellLoc="left")
        t.auto_set_font_size(False)
        t.set_fontsize(7)
        t.scale(1, 1.35)

    ax = fig.add_subplot(gs[1, :])
    ax.axis("off")
    total = data["revenue"].sum()
    kpis = [("Total revenue", f"£{total:,.0f}"), ("Orders", f"{len(data)}"),
            ("Units", f"{data['qty'].sum():,}"),
            ("Avg order", f"£{data['revenue'].mean():,.0f}")]
    for i, (k, v) in enumerate(kpis):
        x = 0.02 + i * 0.25
        ax.text(x, 0.75, k, fontsize=10, color="#666", transform=ax.transAxes)
        ax.text(x, 0.05, v, fontsize=18, fontweight="bold", color=NAVY, transform=ax.transAxes)

    monthly = data.groupby(data["date"].dt.to_period("M"))["revenue"].sum()
    ax = fig.add_subplot(gs[2, 0:2])
    ax.plot(monthly.index.strftime("%b"), monthly.values / 1000, marker="o", color=ACCENT)
    ax.set_title("AFTER: monthly revenue (£k)", fontsize=10, color="#1e8449", loc="left")
    ax.grid(alpha=0.3)

    by_product = data.groupby("product")["revenue"].sum().sort_values()
    ax = fig.add_subplot(gs[2, 2])
    ax.barh(by_product.index, by_product.values / 1000, color=NAVY)
    ax.set_title("AFTER: revenue by product (£k)", fontsize=10, color="#1e8449", loc="left")
    ax.tick_params(axis="y", labelsize=8)

    out = HERE / "docs" / "preview.png"
    out.parent.mkdir(exist_ok=True)
    fig.savefig(out, dpi=110, bbox_inches="tight")
    print(f"Preview written to {out}")


if __name__ == "__main__":
    main()
