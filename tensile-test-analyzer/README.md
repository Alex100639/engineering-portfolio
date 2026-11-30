# Tensile Test Analyser

Automated analysis of tensile test data from universal testing machine exports. For each specimen it finds the elastic modulus, the 0.2 % proof stress, the UTS and the elongation. It then writes plots, an Excel results table and a Markdown report.

![Specimen analysis](docs/ST-01.png)

## What it calculates

| Property | Symbol | Method |
|---|---|---|
| Young's modulus | E | Least-squares fit over the steepest linear window (R² > 0.995) between 10 % and 60 % of max stress |
| 0.2 % proof stress | Rp0.2 | Intersection of the curve with the elastic line offset by 0.2 % strain, linearly interpolated |
| Tensile strength | Rm | Maximum engineering stress |
| Uniform elongation | Ag | Strain at maximum force |
| Elongation after fracture | A | Strain at fracture minus elastic recovery (σ/E) |

**Toe compensation:** grip slack makes the start of the curve non-linear. The strain axis is shifted so that the elastic fit passes through the origin, following ISO 6892-1 practice.

**Fracture detection:** fracture is taken as the first point after Rm where force drops below 60 % of the maximum.

## Validation

The sample data is synthetic and generated with **known** material properties: an S275 steel and an Al 6061-T6, with specimen-to-specimen scatter, grip slack, noise, necking and fracture. This means the analyser can be checked against the true answers:

| Property | Max error across 6 specimens |
|---|---|
| E | 2.4 % |
| Rp0.2 | 0.1 % |
| Rm | 0.4 % |
| Ag | 2.9 % |
| A | 0.03 % |

E is the hardest property to measure. It is very sensitive to strain noise in the small elastic region, which is why real labs use a clip-on extensometer to measure it.

![All specimens](docs/overlay.png)

## Run it

```bash
pip install -r ../requirements.txt
python generate_sample_data.py   # writes 6 test exports to data/raw/
python analyze.py                # writes plots, results.xlsx and report.md to output/
```

Input format: a CSV with a metadata block (gauge length, width, thickness), followed by `Time (s), Extension (mm), Load (kN)` columns. See `data/raw/ST-01.csv`. Other machine formats only need a new `read_export()` function.

## Outputs

- `output/<specimen>.png`: the full curve, plus a zoom on the elastic region showing the offset construction
- `output/overlay.png`: all specimens overlaid
- `output/results.xlsx`: a batch summary (mean ± SD per material), per-specimen results, and a validation sheet
- `output/report.md`: a ready-to-share report

## Limitations

- Assumes strain comes from an extensometer over the gauge length. Crosshead displacement includes machine compliance and would underestimate E.
- Calculates engineering stress and strain only. True stress and strain, and the yield point phenomenon (ReH/ReL) for steels with a distinct yield point, are not computed.

**Tech:** Python, NumPy, pandas, Matplotlib
