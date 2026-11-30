"""Generate deliberately messy regional sales files for the demo.

Each region exports data differently, which is what real clients send:
different column names, date formats, currency strings, stray whitespace,
inconsistent product names, duplicate rows and missing values.
"""

from pathlib import Path

import numpy as np
import pandas as pd

RNG = np.random.default_rng(42)
OUT = Path(__file__).parent / "data" / "raw"

PRODUCTS = {
    "Bearing 6204": 4.80,
    "Hex Bolt M8x40": 0.35,
    "Hydraulic Seal Kit": 18.50,
    "Timing Belt HTD-5M": 12.90,
    "Stepper Motor NEMA17": 21.00,
}
CUSTOMERS = ["Acme Fabrication", "Northbridge Tools", "Kestrel Robotics",
             "Harbour Marine", "Vale Engineering", "Pinnacle Automation"]


def base_orders(n: int, region_seed: int) -> pd.DataFrame:
    rng = np.random.default_rng(region_seed)
    dates = pd.to_datetime("2026-01-01") + pd.to_timedelta(rng.integers(0, 300, n), unit="D")
    products = rng.choice(list(PRODUCTS), n)
    qty = rng.integers(5, 400, n)
    price = np.array([PRODUCTS[p] for p in products]) * rng.uniform(0.9, 1.1, n)
    return pd.DataFrame({
        "date": dates,
        "customer": rng.choice(CUSTOMERS, n),
        "product": products,
        "qty": qty,
        "unit_price": price.round(2),
    })


def messy_names(s: pd.Series) -> pd.Series:
    """Randomly change casing and add whitespace, like hand-typed data."""
    def mangle(v: str) -> str:
        r = RNG.random()
        if r < 0.2:
            return v.upper()
        if r < 0.35:
            return f"  {v.lower()} "
        return v
    return s.map(mangle)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    # North: tidy-ish Excel, UK date strings, a few duplicates.
    north = base_orders(180, 1)
    north["product"] = messy_names(north["product"])
    north = pd.concat([north, north.sample(8, random_state=1)])
    north = north.rename(columns={"date": "Order Date", "customer": "Customer",
                                  "product": "Item", "qty": "Qty", "unit_price": "Unit Price"})
    north["Order Date"] = north["Order Date"].dt.strftime("%d/%m/%Y")
    north.to_excel(OUT / "north_sales.xlsx", index=False)

    # South: CSV, ISO dates, prices as "£1,234.50" strings, missing quantities.
    south = base_orders(150, 2)
    south["product"] = messy_names(south["product"])
    south.loc[south.sample(6, random_state=2).index, "qty"] = np.nan
    south["unit_price"] = south["unit_price"].map(lambda v: f"£{v:,.2f}")
    south = south.rename(columns={"date": "date", "customer": "client",
                                  "product": "product_name", "qty": "quantity",
                                  "unit_price": "price"})
    south["date"] = south["date"].dt.strftime("%Y-%m-%d")
    south.to_csv(OUT / "south_sales.csv", index=False)

    # East: Excel with a title row above the header and blank rows.
    east = base_orders(160, 3)
    east["product"] = messy_names(east["product"])
    east = east.rename(columns={"date": "Date", "customer": "Customer Name",
                                "product": "Product", "qty": "Units",
                                "unit_price": "Price (GBP)"})
    blank = pd.DataFrame([[None] * east.shape[1]] * 3, columns=east.columns)
    east = pd.concat([east.iloc[:50], blank, east.iloc[50:]])
    with pd.ExcelWriter(OUT / "east_sales.xlsx") as xw:
        pd.DataFrame([["EAST REGION – monthly export"]]).to_excel(
            xw, index=False, header=False, startrow=0)
        east.to_excel(xw, index=False, startrow=2)

    print(f"Wrote sample files to {OUT}")


if __name__ == "__main__":
    main()
