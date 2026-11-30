"""Analyse tensile-test exports: modulus, 0.2 % proof stress, UTS, elongation.

Usage:
    python analyze.py --input data/raw --output output

Method (following ISO 6892-1 conventions):
  1. Read specimen geometry from the export header, convert to
     engineering stress / strain.
  2. Find the linear elastic region automatically: the steepest
     well-fitting window between 10 % and 60 % of the maximum stress.
  3. Toe compensation: shift strain so the elastic fit passes through
     the origin (removes grip slack).
  4. Rp0.2: intersection of the curve with the elastic line offset by
     0.2 % strain.
  5. Rm (UTS) and uniform elongation Ag at maximum force.
  6. Fracture: first point after Rm where force falls below 60 % of
     maximum. Elongation after fracture A = total strain at fracture
     minus elastic recovery.
"""

import argparse
import json
from pathlib import Path

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

COLORS = {"S275 steel": "#2a6fdb", "Al 6061-T6": "#d9822b"}


def read_export(path: Path):
    lines = path.read_text().splitlines()
    header_idx = next(i for i, l in enumerate(lines) if l.startswith("Time"))
    meta = dict(l.split(",", 1) for l in lines[1:header_idx] if "," in l)
    df = pd.read_csv(path, skiprows=header_idx)
    df.columns = ["time", "extension", "load"]
    return meta, df


def analyse(meta: dict, df: pd.DataFrame) -> dict:
    L0 = float(meta["Gauge length (mm)"])
    area = float(meta["Width (mm)"]) * float(meta["Thickness (mm)"])
    strain = df["extension"].to_numpy() / L0
    stress = df["load"].to_numpy() * 1000 / area  # MPa

    i_max = int(np.argmax(stress))
    smax = stress[i_max]

    # 2. Linear region: sliding windows on the loading branch only.
    band = np.where((stress[:i_max] > 0.10 * smax) & (stress[:i_max] < 0.60 * smax))[0]
    win = max(8, len(band) // 4)
    best = None
    for start in range(band[0], band[-1] - win + 2):
        idx = np.arange(start, start + win)
        slope, intercept = np.polyfit(strain[idx], stress[idx], 1)
        resid = stress[idx] - (slope * strain[idx] + intercept)
        r2 = 1 - resid.var() / stress[idx].var()
        if r2 > 0.995 and (best is None or slope > best[0]):
            best = (slope, intercept, r2, idx)
    if best is None:
        raise ValueError("no linear elastic region found (R² > 0.995)")
    E, intercept, r2, fit_idx = best

    # 3. Toe compensation.
    strain = strain - (-intercept / E)

    # 4. Rp0.2: first crossing of curve below the offset line, interpolated.
    gap = stress - E * (strain - 0.002)
    search = np.arange(fit_idx[-1], i_max + 1)
    j = search[np.argmax(gap[search] < 0)]
    t = gap[j - 1] / (gap[j - 1] - gap[j])
    rp02 = stress[j - 1] + t * (stress[j] - stress[j - 1])

    # 6. Fracture.
    after = np.arange(i_max, len(stress))
    k = after[np.argmax(stress[after] < 0.6 * smax)] - 1
    elong_break = strain[k] - stress[k] / E

    return {
        "specimen": meta["Specimen ID"],
        "material": meta["Material"],
        "E_GPa": E / 1000,
        "elastic_fit_R2": r2,
        "Rp02_MPa": rp02,
        "UTS_MPa": smax,
        "uniform_elongation_pct": strain[i_max] * 100,
        "elongation_at_break_pct": elong_break * 100,
        "_curve": (strain[: k + 1], stress[: k + 1]),
        "_points": dict(fit=fit_idx, rp02=(rp02 / E + 0.002, rp02), uts=(strain[i_max], smax),
                        brk=(strain[k], stress[k]), E=E),
    }


def plot_specimen(r: dict, out: Path):
    strain, stress = r["_curve"]
    p = r["_points"]
    color = COLORS.get(r["material"], "#444")
    fig, (ax, axz) = plt.subplots(1, 2, figsize=(11, 4.2), gridspec_kw={"width_ratios": [1.6, 1]})
    for a in (ax, axz):
        a.plot(strain * 100, stress, color=color, lw=1.4, label="Test data")
        a.plot(strain[p["fit"]] * 100, stress[p["fit"]], color="#1b1b1b", lw=3, alpha=0.5,
               label="Elastic fit window")
        a.grid(alpha=0.3)
        a.set_xlabel("Engineering strain (%)")
        a.set_ylabel("Engineering stress (MPa)")
    ax.plot(*np.multiply(p["uts"], (100, 1)), "o", color="#c0392b",
            label=f"Rm = {r['UTS_MPa']:.0f} MPa")
    ax.plot(*np.multiply(p["brk"], (100, 1)), "x", color="#1b1b1b", ms=8,
            label=f"A = {r['elongation_at_break_pct']:.1f} %")
    ax.set_title(f"{r['specimen']} — {r['material']}")
    ax.legend(loc="lower right", fontsize=8)

    # Zoom on the elastic region and the offset construction.
    xmax = p["rp02"][0] * 2.2
    xs = np.linspace(0.002, xmax, 50)
    xe = np.linspace(0, xmax, 50)
    axz.plot(xe * 100, p["E"] * xe, ":", color="#1b1b1b", lw=1,
             label="Elastic fit (toe-compensated)")
    axz.plot(xs * 100, p["E"] * (xs - 0.002), "--", color="#666", lw=1, label="0.2 % offset line")
    axz.plot(p["rp02"][0] * 100, p["rp02"][1], "s", color="#27ae60",
             label=f"Rp0.2 = {r['Rp02_MPa']:.0f} MPa")
    axz.set_xlim(0, xmax * 100)
    axz.set_ylim(0, r["Rp02_MPa"] * 1.35)
    axz.set_title(f"Elastic region — E = {r['E_GPa']:.1f} GPa")
    axz.legend(loc="lower right", fontsize=8)
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def plot_overlay(results: list, out: Path):
    fig, ax = plt.subplots(figsize=(8, 4.8))
    seen = set()
    for r in results:
        strain, stress = r["_curve"]
        label = r["material"] if r["material"] not in seen else None
        seen.add(r["material"])
        ax.plot(strain * 100, stress, color=COLORS.get(r["material"], "#444"), lw=1.2,
                alpha=0.85, label=label)
    ax.set_xlabel("Engineering strain (%)")
    ax.set_ylabel("Engineering stress (MPa)")
    ax.set_title("All specimens")
    ax.grid(alpha=0.3)
    ax.legend()
    fig.tight_layout()
    fig.savefig(out, dpi=130)
    plt.close(fig)


def write_report(table: pd.DataFrame, summary: pd.DataFrame, check: pd.DataFrame | None,
                 out: Path):
    def md(df):
        return df.to_markdown(index=False, floatfmt=".2f")

    parts = ["# Tensile test report", "",
             "Method: ISO 6892-1 style analysis with automatic elastic-region "
             "detection, toe compensation and 0.2 % offset proof stress.", "",
             "## Batch summary (mean ± standard deviation)", "", md(summary), "",
             "## Individual specimens", "", md(table), "",
             "![All specimens](overlay.png)", ""]
    if check is not None:
        parts += ["## Validation against known properties", "",
                  "The sample data was generated with known material properties, "
                  "so each result can be compared with the true value.", "", md(check), ""]
    parts += ["## Specimen plots", ""]
    parts += [f"![{s}]({s}.png)" for s in table["specimen"]]
    out.write_text("\n".join(parts) + "\n")


def main():
    here = Path(__file__).parent
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--input", type=Path, default=here / "data" / "raw")
    ap.add_argument("--output", type=Path, default=here / "output")
    ap.add_argument("--truth", type=Path, default=here / "data" / "ground_truth.json",
                    help="optional JSON of known properties to validate against")
    args = ap.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)

    results = []
    for path in sorted(args.input.glob("*.csv")):
        r = analyse(*read_export(path))
        plot_specimen(r, args.output / f"{r['specimen']}.png")
        results.append(r)
    plot_overlay(results, args.output / "overlay.png")

    cols = ["specimen", "material", "E_GPa", "Rp02_MPa", "UTS_MPa",
            "uniform_elongation_pct", "elongation_at_break_pct", "elastic_fit_R2"]
    table = pd.DataFrame(results)[cols]
    metrics = cols[2:7]
    agg = table.groupby("material")[metrics].agg(["mean", "std"])
    summary = pd.DataFrame({"material": agg.index})
    for m in metrics:
        summary[m] = [f"{a:.1f} ± {b:.1f}" for a, b in zip(agg[(m, "mean")], agg[(m, "std")])]

    check = None
    if args.truth.exists():
        truth = json.loads(args.truth.read_text())
        rows = []
        for _, r in table.iterrows():
            t = truth.get(r["specimen"])
            if t:
                rows.append({"specimen": r["specimen"],
                             **{f"{m} error %": (r[m] - t[m]) / t[m] * 100 for m in metrics}})
        check = pd.DataFrame(rows)

    with pd.ExcelWriter(args.output / "results.xlsx") as xw:
        summary.to_excel(xw, sheet_name="Summary", index=False)
        table.to_excel(xw, sheet_name="Specimens", index=False)
        if check is not None:
            check.to_excel(xw, sheet_name="Validation", index=False)
    write_report(table, summary, check, args.output / "report.md")

    pd.set_option("display.width", 160)
    print(table.round(2).to_string(index=False))
    if check is not None:
        print("\nError vs. known properties (%):")
        print(check.round(2).to_string(index=False))
    print(f"\nOutputs written to {args.output}")


if __name__ == "__main__":
    main()
