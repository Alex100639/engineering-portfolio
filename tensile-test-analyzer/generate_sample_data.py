"""Generate synthetic tensile-test exports with known ("ground truth") properties.

Each file mimics a universal testing machine export: a metadata block,
then Time / Extension / Load columns. The curves include a toe region
(grip slack), measurement noise, necking and fracture, so the analyser
has to deal with the same problems as real data.

The true material properties are saved to data/ground_truth.json so the
analysis can be checked against known answers.
"""

import json
from pathlib import Path

import numpy as np

OUT = Path(__file__).parent / "data"

GAUGE_LENGTH = 50.0  # mm, ISO 6892-1 flat specimen
CROSSHEAD = 2.0      # mm/min
SAMPLE_HZ = 50  # extensometer logging rate

MATERIALS = {
    #            E (MPa), yield (MPa), K, m, uniform strain, fracture strain
    "S275 steel": dict(E=205_000, sy=290, K=520, m=0.42, eu=0.17, ef=0.27),
    "Al 6061-T6": dict(E=69_000, sy=276, K=95, m=0.38, eu=0.08, ef=0.12),
}


def engineering_curve(strain, E, sy, K, m, eu, ef):
    """Smooth elastic-plastic curve with hardening, necking and fracture."""
    elastic = E * strain
    plastic = sy + K * np.clip(strain - sy / E, 0, None) ** m
    p = 12  # sharpness of the elastic-plastic knee
    stress = (elastic ** -p + plastic ** -p) ** (-1 / p)
    neck = strain > eu
    stress[neck] *= 1 - 3.5 * (strain[neck] - eu) ** 2 / (ef - eu)
    return stress


def make_specimen(material, props, rng):
    width = rng.normal(12.5, 0.03)
    thickness = rng.normal(3.0, 0.02)
    area = width * thickness

    # Specimen-to-specimen scatter, as in a real batch.
    true = {k: v * rng.normal(1, 0.015) if k in ("sy", "K") else v for k, v in props.items()}
    true["E"] = props["E"] * rng.normal(1, 0.01)
    true["ef"] = props["ef"] * rng.normal(1, 0.04)

    strain = np.linspace(1e-7, true["ef"], int(true["ef"] * GAUGE_LENGTH / (CROSSHEAD / 60) * SAMPLE_HZ))
    stress = engineering_curve(strain, **true)
    load = stress * area / 1000  # kN

    toe = 0.04 * (1 - np.exp(-load / 0.6))  # grip slack takes up 0.04 mm
    extension = strain * GAUGE_LENGTH + toe

    # Add a short pre-load slack region where the load barely rises.
    slack = np.linspace(0, 0.05, 30)
    extension = np.concatenate([slack, extension + 0.05])
    load = np.concatenate([np.zeros_like(slack), load])

    # Fracture: load collapses over a few samples.
    tail = np.linspace(load[-1] * 0.3, 0.0, 5)
    extension = np.concatenate([extension, extension[-1] + np.arange(1, 6) * 0.003])
    load = np.concatenate([load, tail])

    load = load + rng.normal(0, 0.015, load.size)
    extension = extension + rng.normal(0, 0.0005, extension.size)
    time = extension / (CROSSHEAD / 60)

    uts = stress.max()
    truth = {
        "material": material,
        "E_GPa": true["E"] / 1000,
        "UTS_MPa": float(uts),
        "uniform_elongation_pct": float(strain[stress.argmax()] * 100),
        # Elongation after fracture = total strain minus elastic recovery.
        "elongation_at_break_pct": float((strain[-1] - stress[-1] / true["E"]) * 100),
    }
    # 0.2 % proof stress of the generated curve, found numerically.
    offset = stress - true["E"] * (strain - 0.002)
    truth["Rp02_MPa"] = float(stress[np.argmax(offset < 0)])
    return dict(width=width, thickness=thickness, time=time, extension=extension,
                load=load, truth=truth)


def write_export(path, specimen_id, material, s):
    lines = [
        "Tensile Test Export",
        f"Specimen ID,{specimen_id}",
        f"Material,{material}",
        "Standard,ISO 6892-1 Method A",
        f"Gauge length (mm),{GAUGE_LENGTH}",
        f"Width (mm),{s['width']:.3f}",
        f"Thickness (mm),{s['thickness']:.3f}",
        f"Crosshead speed (mm/min),{CROSSHEAD}",
        "",
        "Time (s),Extension (mm),Load (kN)",
    ]
    lines += [f"{t:.2f},{e:.4f},{f:.4f}" for t, e, f in zip(s["time"], s["extension"], s["load"])]
    path.write_text("\n".join(lines) + "\n")


def main():
    rng = np.random.default_rng(7)
    raw = OUT / "raw"
    raw.mkdir(parents=True, exist_ok=True)
    truth = {}
    for prefix, (material, props) in zip(("ST", "AL"), MATERIALS.items()):
        for i in range(1, 4):
            sid = f"{prefix}-{i:02d}"
            s = make_specimen(material, props, rng)
            write_export(raw / f"{sid}.csv", sid, material, s)
            truth[sid] = s["truth"]
    (OUT / "ground_truth.json").write_text(json.dumps(truth, indent=2))
    print(f"Wrote {len(truth)} test files to {raw}")


if __name__ == "__main__":
    main()
