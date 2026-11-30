# Excel Report Automation

Turns messy sales exports from several sources into one clean, formatted Excel report with native charts, in a single command.

![Before and after](docs/preview.png)

## The problem

Each region sends its data in a different shape:

| File | What's wrong with it |
|---|---|
| `north_sales.xlsx` | UK dates as text (`22/05/2026`), duplicate rows, inconsistent product casing |
| `south_sales.csv` | Different column names (`client`, `quantity`), prices as text (`£1,234.50`), missing quantities |
| `east_sales.xlsx` | A title row above the header, blank rows in the middle, ISO dates |

Doing this by hand every month is slow and error-prone.

## What the script does

1. **Finds the real header row**, even when there is a title or blank rows above it.
2. **Maps column names** from any known alias (`Item` / `product_name` / `Product` → `product`).
3. **Parses dates safely.** ISO (`2026-09-12`) and UK day-first (`12/09/2026`) dates are parsed separately, so 12 September is never misread as 9 December.
4. **Cleans values.** It strips `£` and thousands separators, trims whitespace, and merges spelling variants of the same product (15 variants → 5 products).
5. **Removes problems and logs them.** Blank rows, duplicates and rows with missing data are dropped, and every fix is recorded in a *Data Quality* sheet.
6. **Builds the report**, with these sheets:
   - **Summary**: KPIs and a monthly revenue line chart
   - **By Region** and **By Product**: pivot tables with bar charts
   - **Clean Data**: the merged dataset with filters and frozen headers
   - **Data Quality**: an audit trail of every change made

All charts are native Excel charts, so they update and can be edited in Excel.

## Run it

```bash
pip install -r ../requirements.txt
python generate_sample_data.py   # creates the messy demo files in data/raw/
python build_report.py           # writes output/sales_report.xlsx
```

Use your own files:

```bash
python build_report.py --input path/to/exports --output report.xlsx
```

Example console output:

```
  [East] Removed blank rows: 3
  [North] Removed duplicate rows: 8
  [South] Dropped rows with missing date/qty/price: 6
  [All] Merged product name spellings: 15 variants -> 5 products
Report written to output/sales_report.xlsx
```

## Web version

`app.py` puts the same pipeline behind a simple web page. Users upload their files, check the KPIs, charts and data-quality log, and download the Excel report. Nothing needs to be installed on their computer.

```bash
streamlit run app.py      # opens http://localhost:8501
```

Click **Try it with sample data** to see a demo without uploading anything. Files that can't be recognised are skipped and listed in the *Data quality* tab rather than crashing the app.

## Adapting it to a new client

Most changes are confined to the `ALIASES` dictionary at the top of `build_report.py`. Add the client's column names there and the rest of the pipeline works unchanged.

**Tech:** Python, pandas, openpyxl
