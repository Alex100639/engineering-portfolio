"""Multilingual quote builder: fill in a quote, download it as PDF or Excel.

Run locally:
    streamlit run app.py
"""

import base64
import json
import random
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import streamlit as st

from i18n import LANG_CODES, LANG_NAMES, t
from quote import (CURRENCIES, ITEM_COLS, build_pdf, build_xlsx, clean_items, compute,
                   fmt_money, read_catalogue, summary_rows)

HERE = Path(__file__).parent
ss = st.session_state

st.set_page_config(page_title="Quote Builder", page_icon="🧾", layout="wide")

SELLER = ["name", "address", "email", "phone", "tax_id", "bank"]
CUSTOMER = ["company", "contact", "address", "email", "phone"]
QUOTE_FIELDS = ["quote_no", "quote_date", "valid_until", "reference", "overall_disc", "shipping",
                "payment_terms", "delivery", "notes"]
SETTINGS = ["ui_lang", "doc_lang", "currency", "default_tax", "incl_tax"]


def empty_items() -> pd.DataFrame:
    return pd.DataFrame({"sku": pd.Series(dtype="str"), "desc": pd.Series(dtype="str"),
                         "qty": pd.Series(dtype="float"), "unit": pd.Series(dtype="str"),
                         "price": pd.Series(dtype="float"), "disc": pd.Series(dtype="float"),
                         "tax": pd.Series(dtype="float")})


def sample_catalogue() -> pd.DataFrame:
    return pd.read_csv(HERE / "sample_catalogue.csv").rename(
        columns={"Code": "sku", "Description": "desc", "Unit": "unit", "Unit price": "price"})


def new_quote_no() -> str:
    return f"Q-{date.today():%Y%m%d}-{random.randint(100, 999)}"


def init() -> None:
    if "ready" in ss:
        return
    defaults = {
        "f_ui_lang": "en", "f_doc_lang": "en", "f_currency": "GBP", "f_default_tax": 20.0,
        "f_incl_tax": False, "f_quote_no": new_quote_no(), "f_quote_date": date.today(),
        "f_valid_until": date.today() + timedelta(days=30), "f_overall_disc": 0.0,
        "f_shipping": 0.0,
    }
    for k in [f"f_s_{x}" for x in SELLER] + [f"f_c_{x}" for x in CUSTOMER] + \
             ["f_reference", "f_payment_terms", "f_delivery", "f_notes"]:
        defaults[k] = ""
    ss.update(defaults)
    ss.update(base_rows=empty_items(), items_live=empty_items(), ed_ver=0, logo=None,
              catalogue=sample_catalogue(), cat_custom=False, msg=None, prev_ui="en", logo_ver=0,
              ready=True)


init()
# Keep every form value alive across reruns, even when a widget's label changes
# with the interface language.
for _k in [k for k in ss.keys() if k.startswith("f_")]:
    ss[_k] = ss[_k]

L = ss.f_ui_lang


# ------------------------------------------------------------------ callbacks
def snapshot_items() -> None:
    """Copy the editor's current rows into the base table and rebuild the editor."""
    ss.base_rows = ss.items_live.copy()
    ss.ed_ver += 1


def on_ui_lang() -> None:
    if ss.f_doc_lang == ss.prev_ui:  # quote language was following the interface
        ss.f_doc_lang = ss.f_ui_lang
    ss.prev_ui = ss.f_ui_lang
    snapshot_items()


def on_catalogue_upload() -> None:
    f = ss.get("cat_file")
    if f is None:
        return
    try:
        ss.catalogue, ss.cat_custom = read_catalogue(f.name, f.getvalue()), True
    except Exception:
        ss.msg = ("error", "cat_error")


def add_from_catalogue() -> None:
    picked = ss.get("cat_pick") or []
    if not picked:
        return
    cat = ss.catalogue.loc[picked]
    unit_default = t("doc_unit_default", ss.f_doc_lang)
    rows = pd.DataFrame({"sku": cat["sku"].astype(str), "desc": cat["desc"].astype(str), "qty": 1.0,
                         "unit": cat["unit"].replace("", unit_default).fillna(unit_default).astype(str),
                         "price": cat["price"].astype(float), "disc": 0.0,
                         "tax": float(ss.f_default_tax)})
    ss.base_rows = pd.concat([ss.items_live, rows], ignore_index=True)
    ss.ed_ver += 1
    ss.cat_pick = []
    ss.msg = ("success", "cat_added", len(rows))


def profile_dict() -> dict:
    d = {k: ss[f"f_s_{k}"] for k in SELLER}
    if ss.logo:
        d["logo"] = base64.b64encode(ss.logo).decode()
    return d


def apply_profile(d: dict) -> None:
    for k in SELLER:
        ss[f"f_s_{k}"] = str(d.get(k, "") or "")
    if d.get("logo"):
        ss.logo = base64.b64decode(d["logo"])


def on_profile_upload() -> None:
    f = ss.get("profile_file")
    if f is None:
        return
    try:
        apply_profile(json.loads(f.getvalue()))
        ss.msg = ("success", "loaded")
    except Exception:
        ss.msg = ("error", "load_error")


def on_quote_upload() -> None:
    f = ss.get("quote_file")
    if f is None:
        return
    try:
        d = json.loads(f.getvalue())
        apply_profile(d.get("seller", {}))
        for k in CUSTOMER:
            ss[f"f_c_{k}"] = str(d.get("customer", {}).get(k, "") or "")
        for k in QUOTE_FIELDS:
            if k in d:
                v = d[k]
                ss[f"f_{k}"] = date.fromisoformat(v) if k in ("quote_date", "valid_until") else v
        for k in SETTINGS[1:]:
            if k in d.get("settings", {}):
                ss[f"f_{k}"] = d["settings"][k]
        items = pd.DataFrame(d.get("items", []))
        ss.base_rows = items.reindex(columns=ITEM_COLS) if len(items) else empty_items()
        ss.items_live = ss.base_rows.copy()
        ss.ed_ver += 1
        ss.msg = ("success", "loaded")
    except Exception:
        ss.msg = ("error", "load_error")


def on_new_quote() -> None:
    for k in CUSTOMER:
        ss[f"f_c_{k}"] = ""
    ss.update(f_quote_no=new_quote_no(), f_quote_date=date.today(),
              f_valid_until=date.today() + timedelta(days=30), f_reference="",
              f_overall_disc=0.0, f_shipping=0.0, f_notes="",
              base_rows=empty_items(), items_live=empty_items())
    ss.ed_ver += 1


def on_example() -> None:
    ss.update(
        f_s_name="Northbridge Precision Ltd", f_s_address="Unit 4, Riverside Works\nSheffield S3 8RQ\nUnited Kingdom",
        f_s_email="sales@example.com", f_s_phone="+44 114 000 0000", f_s_tax_id="GB 123 4567 89",
        f_s_bank="Example Bank · Sort code 00-00-00 · Account 00000000",
        f_c_company="Atlas Robotics GmbH", f_c_contact="Ms. Weber",
        f_c_address="Industriestraße 12\n70565 Stuttgart\nGermany", f_c_email="purchasing@example.com",
        f_c_phone="", f_reference="Gantry rebuild – phase 1", f_overall_disc=5.0, f_shipping=25.0,
        f_payment_terms="30 days net", f_delivery="2–3 weeks from order",
        f_notes="Prices exclude installation.",
    )
    pick = sample_catalogue().iloc[[7, 8, 4, 5, 15]].copy()
    pick["qty"] = [4, 4, 2, 6, 8]
    pick["disc"] = [10, 0, 0, 0, 0]
    pick["tax"] = float(ss.f_default_tax)
    ss.base_rows = pick[ITEM_COLS].reset_index(drop=True)
    ss.items_live = ss.base_rows.copy()
    ss.ed_ver += 1


# -------------------------------------------------------------------- sidebar
# Interface language sits at the top of the page so it is visible even when the
# sidebar is collapsed (narrow windows, phones).
head, lang_col = st.columns([4, 1], vertical_alignment="bottom")
lang_col.selectbox("🌐 " + t("ui_lang", L), LANG_CODES, format_func=LANG_NAMES.get,
                   key="f_ui_lang", on_change=on_ui_lang)

with st.sidebar:
    st.selectbox("📄 " + t("doc_lang", L), LANG_CODES, format_func=LANG_NAMES.get,
                 key="f_doc_lang", help=t("doc_lang_help", L))
    st.selectbox("💱 " + t("currency", L), list(CURRENCIES),
                 format_func=lambda c: f"{c} ({CURRENCIES[c][0]})", key="f_currency",
                 on_change=snapshot_items)
    st.number_input(t("default_tax", L), 0.0, 100.0, step=0.5, key="f_default_tax",
                    help=t("default_tax_help", L), on_change=snapshot_items)
    st.toggle(t("prices_incl", L), key="f_incl_tax")

    st.divider()
    with st.expander("🏢 " + t("your_company", L), expanded=not ss.f_s_name):
        st.text_input(t("company_name", L), key="f_s_name")
        st.text_area(t("address", L), key="f_s_address", height=80)
        st.text_input(t("email", L), key="f_s_email")
        st.text_input(t("phone", L), key="f_s_phone")
        st.text_input(t("tax_id", L), key="f_s_tax_id")
        st.text_area(t("bank", L), key="f_s_bank", height=68)
        logo_file = st.file_uploader(t("logo", L), type=["png", "jpg", "jpeg"], key=f"logo_file_{ss.logo_ver}")
        if logo_file is not None:
            ss.logo = logo_file.getvalue()
        if ss.logo:
            st.image(ss.logo, width=120)
            if st.button(t("remove_logo", L)):
                ss.logo = None
                ss.logo_ver += 1
                st.rerun()
        st.caption(t("profile_help", L))
        st.download_button("💾 " + t("save_profile", L), json.dumps(profile_dict(), ensure_ascii=False, indent=2),
                           file_name="company_profile.json", mime="application/json", on_click="ignore",
                           width="stretch")
        st.file_uploader(t("load_profile", L), type=["json"], key="profile_file", on_change=on_profile_upload)

    st.divider()
    st.subheader("📁 " + t("files", L))
    c1, c2 = st.columns(2)
    c1.button("➕ " + t("new_quote", L), on_click=on_new_quote, help=t("new_quote_help", L), width="stretch")
    c2.button("✨ Demo", on_click=on_example, width="stretch")
    st.file_uploader(t("open_quote", L), type=["json"], key="quote_file", on_change=on_quote_upload)
    st.caption("🔒 " + t("privacy", L))

D, CUR = ss.f_doc_lang, ss.f_currency
SYM, DEC = CURRENCIES[CUR]
DATE_FMT = {"de": "DD.MM.YYYY", "zh": "YYYY/MM/DD", "ja": "YYYY/MM/DD", "ko": "YYYY/MM/DD"}.get(L, "DD/MM/YYYY")

# ----------------------------------------------------------------------- main
head.title("🧾 " + t("title", L))
head.caption(t("tagline", L) + "  \n⚙️ " + t("sidebar_hint", L))

if ss.msg:
    kind, key, *n = ss.msg
    getattr(st, kind)(t(key, L, n=n[0]) if n else t(key, L))
    ss.msg = None

left, right = st.columns(2, gap="large")
with left:
    st.subheader("👤 " + t("customer", L))
    st.text_input(t("cust_company", L), key="f_c_company")
    st.text_input(t("contact", L), key="f_c_contact")
    st.text_area(t("address", L), key="f_c_address", height=80)
    a, b = st.columns(2)
    a.text_input(t("email", L), key="f_c_email")
    b.text_input(t("phone", L), key="f_c_phone")
with right:
    st.subheader("📋 " + t("details", L))
    st.text_input(t("quote_no", L), key="f_quote_no")
    a, b = st.columns(2)
    a.date_input(t("quote_date", L), key="f_quote_date", format=DATE_FMT)
    b.date_input(t("valid_until", L), key="f_valid_until", format=DATE_FMT)
    st.text_input(t("reference", L), key="f_reference")

# Catalogue
with st.expander("📦 " + t("catalogue", L), expanded=ss.items_live.empty):
    st.caption(t("cat_help", L))
    a, b = st.columns([1, 2])
    a.file_uploader(t("cat_upload", L), type=["csv", "xlsx"], key="cat_file", on_change=on_catalogue_upload)
    cat = ss.catalogue
    with b:
        if not ss.cat_custom:
            st.info(t("cat_sample", L))
        st.caption(t("cat_count", L, n=len(cat)))
        st.multiselect(
            t("cat_search", L), cat.index.tolist(), key="cat_pick",
            format_func=lambda i: " · ".join(x for x in (str(cat.at[i, "sku"]), str(cat.at[i, "desc"]),
                                                       fmt_money(float(cat.at[i, "price"]), CUR, L)) if x),
        )
        st.button("➕ " + t("cat_add", L), on_click=add_from_catalogue, type="primary",
                  disabled=not ss.get("cat_pick"))

# Line items
st.subheader("🧮 " + t("items", L))
st.caption(t("items_help", L))
money_fmt = ("%d" if DEC == 0 else f"%.{DEC}f")
money_fmt = f"{money_fmt} {SYM}" if D in ("de", "fr", "es") else f"{SYM} {money_fmt}"
edited = st.data_editor(
    ss.base_rows, key=f"editor_{ss.ed_ver}", num_rows="dynamic", hide_index=True, width="stretch",
    column_order=ITEM_COLS,
    column_config={
        "sku": st.column_config.TextColumn(t("col_sku", L), width="small"),
        "desc": st.column_config.TextColumn(t("col_desc", L), width="large"),
        "qty": st.column_config.NumberColumn(t("col_qty", L), min_value=0.0, default=1.0, width="small"),
        "unit": st.column_config.TextColumn(t("col_unit", L), default=t("doc_unit_default", D), width="small"),
        "price": st.column_config.NumberColumn(t("col_price", L), min_value=0.0, format=money_fmt),
        "disc": st.column_config.NumberColumn(t("col_disc", L), min_value=0.0, max_value=100.0,
                                              default=0.0, width="small"),
        "tax": st.column_config.NumberColumn(t("col_tax", L), min_value=0.0, max_value=100.0,
                                             default=float(ss.f_default_tax), width="small"),
    },
)
ss.items_live = edited

items = clean_items(edited, float(ss.f_default_tax), t("doc_unit_default", D))

# Adjustments + summary
left, right = st.columns([3, 2], gap="large")
with left:
    st.subheader("⚙️ " + t("adjust", L))
    a, b = st.columns(2)
    a.number_input(t("overall_disc", L), 0.0, 100.0, step=1.0, key="f_overall_disc")
    b.number_input(f"{t('shipping_in', L)} ({SYM})", 0.0, step=1.0, key="f_shipping")
    st.subheader("📝 " + t("terms", L))
    a, b = st.columns(2)
    a.text_input(t("payment_terms", L), key="f_payment_terms")
    b.text_input(t("delivery", L), key="f_delivery")
    st.text_area(t("notes", L), key="f_notes", height=80)

calc = compute(items, float(ss.f_overall_disc), float(ss.f_shipping), float(ss.f_default_tax),
               bool(ss.f_incl_tax), DEC)
q = {
    "doc_lang": D, "currency": CUR, "incl_tax": bool(ss.f_incl_tax), "default_tax": float(ss.f_default_tax),
    "ship_tax": float(ss.f_default_tax), "overall_disc": float(ss.f_overall_disc),
    "seller": {k: ss[f"f_s_{k}"] for k in SELLER}, "customer": {k: ss[f"f_c_{k}"] for k in CUSTOMER},
    "quote_no": ss.f_quote_no or new_quote_no(), "quote_date": ss.f_quote_date,
    "valid_until": ss.f_valid_until, "reference": ss.f_reference, "payment_terms": ss.f_payment_terms,
    "delivery": ss.f_delivery, "notes": ss.f_notes, "logo": ss.logo, "calc": calc,
}

with right:
    st.subheader("💷 " + t("summary", L))
    with st.container(border=True):
        for label, value, is_total in summary_rows(q, L):
            a, b = st.columns([3, 2])
            if is_total:
                a.markdown(f"**{label}**")
                b.markdown(f"<div style='text-align:right;font-size:1.35rem;font-weight:700'>"
                           f"{fmt_money(value, CUR, L)}</div>", unsafe_allow_html=True)
            else:
                a.write(label)
                b.markdown(f"<div style='text-align:right'>{fmt_money(value, CUR, L)}</div>",
                           unsafe_allow_html=True)

# Downloads
st.divider()
st.subheader("⬇️ " + t("download", L))
safe_no = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in q["quote_no"])
saved = {
    "settings": {k: ss[f"f_{k}"] for k in SETTINGS[1:]},
    "seller": profile_dict(), "customer": q["customer"],
    **{k: (ss[f"f_{k}"].isoformat() if isinstance(ss[f"f_{k}"], date) else ss[f"f_{k}"]) for k in QUOTE_FIELDS},
    "items": edited.astype(object).where(edited.notna(), None).to_dict("records"),
}
a, b, c = st.columns(3)
if items.empty:
    st.info(t("no_items", L))
else:
    a.download_button("📄 " + t("dl_pdf", L), build_pdf(q), file_name=f"{safe_no}.pdf",
                      mime="application/pdf", type="primary", on_click="ignore", width="stretch")
    b.download_button("📊 " + t("dl_xlsx", L), build_xlsx(q), file_name=f"{safe_no}.xlsx",
                      mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                      on_click="ignore", width="stretch")
c.download_button("💾 " + t("dl_json", L), json.dumps(saved, ensure_ascii=False, indent=2),
                  file_name=f"{safe_no}.json", mime="application/json", on_click="ignore", width="stretch")

if not items.empty:
    with st.expander("👁️ " + t("preview", L)):
        prev = calc["lines"].rename(columns={k: t(f"col_{k}", D) for k in
                                             ("sku", "desc", "qty", "unit", "price", "disc", "tax", "amount")})
        st.dataframe(prev, hide_index=True, width="stretch")
