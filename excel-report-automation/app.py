"""Web version of the report builder: upload files, preview, download the report.

Run locally:
    streamlit run app.py
"""

import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from build_report import build

HERE = Path(__file__).parent
SAMPLE_DIR = HERE / "data" / "raw"

st.set_page_config(page_title="Sales Report Builder", page_icon="📊", layout="wide")

st.title("📊 Sales Report Builder")
st.write(
    "Upload your regional sales exports (Excel or CSV). The tool cleans them, "
    "merges them and builds a formatted Excel report with charts."
)

with st.expander("What files work?"):
    st.markdown(
        "- **Formats:** `.xlsx` or `.csv`, one file per region.\n"
        "- **File name sets the region:** `north_sales.xlsx` → *North*.\n"
        "- **Columns needed:** date, customer, product, quantity, unit price. "
        "Common spellings are recognised, e.g. *Order Date*, *Client*, *Item*, "
        "*Units*, *Price (GBP)*.\n"
        "- Title rows, blank rows, duplicates, `£1,234.50` text prices and mixed "
        "date formats are handled automatically."
    )

uploads = st.file_uploader("Upload files", type=["xlsx", "csv"], accept_multiple_files=True)
use_sample = st.button("No files to hand? Try it with sample data")


@st.cache_data(show_spinner=False)
def run(files: tuple[tuple[str, bytes], ...]):
    """Write the uploads to a temp folder, build the report, return results."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        inp = tmp / "in"
        inp.mkdir()
        for name, content in files:
            (inp / Path(name).name).write_bytes(content)
        out = tmp / "sales_report.xlsx"
        data, log = build(inp, out)
        return data, log, out.read_bytes()


if use_sample:
    st.session_state.files = tuple(
        (p.name, p.read_bytes()) for p in sorted(SAMPLE_DIR.iterdir())
        if p.suffix in {".xlsx", ".csv"})
elif uploads:
    st.session_state.files = tuple((u.name, u.getvalue()) for u in uploads)

files = st.session_state.get("files")
if not files:
    st.info("Upload one or more files to get started.")
    st.stop()

st.caption("Files: " + ", ".join(name for name, _ in files))
try:
    with st.spinner("Cleaning data and building report…"):
        data, log, report = run(files)
except ValueError as e:
    st.error(f"Couldn't build the report: {e}")
    st.stop()

st.download_button("⬇️ Download Excel report", report, file_name="sales_report.xlsx",
                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   type="primary")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Total revenue", f"£{data['revenue'].sum():,.0f}")
c2.metric("Orders", f"{len(data):,}")
c3.metric("Units sold", f"{data['qty'].sum():,}")
c4.metric("Average order", f"£{data['revenue'].mean():,.0f}")

overview, quality, clean = st.tabs(["Overview", "Data quality", "Clean data"])

with overview:
    left, right = st.columns([3, 2])
    # "2026-01" style labels keep the axis to the months that have data.
    monthly = data.groupby(data["date"].dt.strftime("%Y-%m"))["revenue"].sum()
    left.subheader("Monthly revenue")
    left.line_chart(monthly.rename_axis("Month").rename("Revenue (£)"))
    right.subheader("Revenue by region")
    right.bar_chart(data.groupby("region")["revenue"].sum().rename_axis("Region")
                    .rename("Revenue (£)"))
    st.subheader("Revenue by product")
    by_product = (data.groupby("product")["revenue"].sum().rename_axis("Product")
                  .rename("Revenue (£)").reset_index())
    st.bar_chart(by_product, x="Product", y="Revenue (£)", horizontal=True,
                 sort="-Revenue (£)")

with quality:
    st.write("Every change the tool made to your data:")
    st.dataframe(pd.DataFrame(log, columns=["Region", "Check", "Result"]).astype(str),
                 hide_index=True, width="stretch")

with clean:
    st.dataframe(
        data[["date", "region", "customer", "product", "qty", "unit_price", "revenue"]],
        hide_index=True, width="stretch",
        column_config={
            "date": st.column_config.DateColumn("Date", format="YYYY-MM-DD"),
            "unit_price": st.column_config.NumberColumn("Unit price", format="£%.2f"),
            "revenue": st.column_config.NumberColumn("Revenue", format="£%.2f"),
        },
    )
