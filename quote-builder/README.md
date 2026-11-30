# Quote Builder

A multilingual web app for building professional quotations and downloading them as PDF or Excel.

**Languages:** English, 中文, Deutsch, 日本語, Français, Español, 한국어. The interface and the quote can use different languages, e.g. a Chinese-speaking user can produce a German quote.

## Features

| Area | What it does |
|---|---|
| Language | 7 languages, switched instantly without losing anything already typed. Numbers, dates and currency follow local conventions (`1.234,56 €`, `2026年11月30日`, `£1,234.56`). |
| Currencies | GBP, EUR, USD, CNY, JPY, KRW, CHF, HKD, AUD, CAD, SGD, with the right number of decimals (JPY and KRW have none). |
| Line items | Editable table with code, description, quantity, unit, unit price, per-line discount and per-line tax rate. |
| Product catalogue | Upload a CSV/Excel price list once and add products with a click. Column names are recognised in several languages (`单价`, `Preis`, `単価`, …). A sample catalogue is built in. |
| Tax | Net or tax-inclusive prices, mixed tax rates with a breakdown per rate, an overall discount and shipping. |
| PDF | A clean A4 quote with logo, company details, customer block, items, totals, terms and bank details. Chinese, Japanese and Korean fonts are embedded, so it displays correctly in any viewer. |
| Excel | The same quote with live formulas, so the customer or a colleague can change quantities and see the totals update. |
| Save and reuse | Save the company profile (including the logo) and whole quotes as small JSON files, then reopen them later. Nothing is stored on the server. |

## Run it

```bash
pip install -r ../requirements.txt
streamlit run app.py
```

Click **✨ Demo** in the sidebar to load an example quote.

The PDF needs a font with Chinese, Japanese and Korean characters for those languages. On Streamlit Cloud this is installed from the repository-level `packages.txt` (`fonts-wqy-zenhei`). Locally, the app looks for a `.ttf`/`.ttc` in `fonts/`, then for common system fonts.

## Files

- `app.py`: the Streamlit interface
- `quote.py`: calculations, number and date formatting, PDF and Excel export
- `i18n.py`: all interface and document text, one tuple per string
- `sample_catalogue.csv`: the demo price list

**Tech:** Python, Streamlit, pandas, ReportLab, openpyxl
