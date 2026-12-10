# Structure renders (3D molecular figures, VESTA style)

Ball-and-stick figures of molecules from `.xyz` files: one figure per structure, plus labelled grids of conformer ensembles. Reference implementation: `scripts/render_structures.py` (copy of the Paper 2 script; edit the `STATES`/`ENSEMBLES` maps and paths for a new project).

## Format rule (exception to "vector EPS")
Shaded 3D renders are true raster content. Deliver a **600 dpi PNG** and an **EPS that wraps it** (PostScript level 3, lossless Flate). Keep the editable sources next to them: `.pov` (POV-Ray scene) and `.vesta` (VESTA file).

| Output | Purpose |
|---|---|
| `<name>.png` | 600 dpi render, width = print width |
| `<name>.eps` | manuscript file (PNG inside, Flate, physical size in the BoundingBox) |
| `<name>.pov` | editable POV-Ray scene |
| `<name>.vesta` | editable VESTA file (user fine-tuning) |

Widths: print width of the journal column — 86 mm single structure / 178 mm grids for revtex APS (89 / 183 mm for Nature-family). No frame, no axes: the closed-frame rule applies to plots, not to structure renders.

## Style (user's VESTA look)
| Element | Colour | POV-Ray radius (Å) | VESTA radius (Å) |
|---|---|---|---|
| H | `#1818f9` (blue) | 0.17 | 0.46 |
| C | `#f98e21` (orange) | 0.30 | 0.77 |
| O | `#f8211f` (red) | 0.28 | 0.74 |
| Zr | `#c68042` = rgb(198,128,66) (**padrão do usuário, 2026-11-13**) | 0.42 (cristal) | 1.60 |

- Bonds: cylinders r = 0.10 Å, split at mid-length, each half in its atom's colour; bonded if d < 1.2 × (sum of covalent radii).
- White background, no axes, no labels on single structures.
- Finish (user, 2026-11-18): polished billiard balls, `ambient 0.16 diffuse 0.72 specular 1.0 roughness 0.0015 phong 1.0 phong_size 70`; key light 1.0 upper-left-front (NOT shadowless: shadowless lights give no highlight), fill light 0.25 shadowless. Same values as `~/skills/vasp_plot/scripts/povray_style.py` (single source); never add `reflection` (grainy). Legend keys = rendered spheres with this finish, not flat circles.
- Colours sampled from a VESTA render; other elements: sample the same way (sphere body, away from the highlight).
- **Cores fixadas pelo usuário (usar sempre):** Zr `#c68042` (198,128,66), O `#f8211f` (vermelho). Vacância de O adicionada: `#87cefa` (135,206,250), esfera quase opaca (transmit ≤ 0,15) + anel escuro; cinza claro some no meio da rede (2026-11-13). Referência de cristal com células/supercélulas dopadas: `~/work_cp2k/ZrO2/ZrO2:Y_Ryan/Figures/fases_zro2/make_fig_fases.py`.
- Supercélula com defeito: escolher dopante/vacância só em sítios internos (fora das faces, senão aparecem repetidos como imagens) e medir vizinhança por distância DIRETA, não `get_distance` (imagem mínima junta átomos que na figura ficam longe).

## Orientation
1. Normal of the best-fit plane of **all atoms** (smallest-variance axis) along the view axis: chains open, nothing stacked in depth.
2. First principal axis of the heavy atoms horizontal.
3. A characteristic group of the molecule on the right (choose one per project and keep it fixed; in the reference script: the carboxyl carbon, C bonded to two O); rotate 180° about the view axis if needed. Edit `orient()` for another molecule.
Same rule for every structure, so states are comparable. The user changes the view in `.vesta`/`.pov`.

## Conformer grids
- One PNG per conformer (+ `.pov`, `.vesta`) in `ensembles/<state>/conf_NN`, then one grid per state.
- **Same scale in every cell**: one common view window = the largest extents of all conformers of that state.
- 5 columns (2 rows for 10 conformers); fewer conformers → one row. 600 dpi, same as single structures.
- Label `conf N` above each cell, Times (Liberation Serif) at **10 pt print size** (`font_px = 10/72 × dpi`). Populations go in the caption or a table, not in the cells.
- Legend row under the grid: one sphere per element with its symbol.

## Commands
```bash
conda create -y -n render_env -c conda-forge python=3.11 povray ase pillow numpy   # once, no root
~/.conda/envs/render_env/bin/python scripts/render_structures.py --states N A B D            # single structures, 86 mm
~/.conda/envs/render_env/bin/python scripts/render_structures.py --ensembles --states N A B D # grids, 178 mm
# second ensemble (e.g. water): inputs <tag>_<state>_water_top1.xyz / _top10_ensemble.xyz, same commands plus --suffix water  (2026-10-23)
```

## Pitfalls
| Symptom | Cause | Fix |
|---|---|---|
| Orange renders as tan, colours washed out | POV-Ray treats `rgb` as linear light and gamma-encodes output | convert sRGB hex to linear before writing the `.pov` |
| `orthographic` keyword fails to parse (POV-Ray 3.7 conda build) | build quirk | perspective camera 1000 Å away with explicit `angle`, `right`, `up` (parallax < 0.5 %) |
| EPS of 15–20 MB | PIL writes uncompressed EPS | write the EPS directly: zlib + ASCII85, `/FlateDecode` image, level 3 |
| `gs eps2write` with `ColorImageFilter=/FlateEncode` → rangecheck | Ghostscript 9.27 only offers lossy JPEG there | do not use `eps2write` for this; use gs only to validate (`-sDEVICE=nullpage`) |
| Atoms tiny in VESTA | VESTA draws ball-and-stick at 0.4 × the stored radius, and reads `STRUC` as fractional coordinates | store VESTA default radii (H 0.46, C 0.77, O 0.74); write a P1 box (`CELLP`, extent + 10 Å) with fractional coordinates |
| Prenyl/alkyl chains stacked in depth | ring plane used as the view plane | use the best-fit plane of all atoms |
| `Cannot open input file` with a path like `.../relatório_posdoc/...` | POV-Ray 3.7 cannot open paths with non-ASCII characters | run povray with `cwd=` the panel folder and bare file names (`+Iname.pov +Oname.png`); 2026-11-11, BaZrS3 `make_config_figure.py` |
| Molecules small inside grid cells | common scale across conformers (intended) | accept, or use fewer columns |
| Termination on the hcp site looks like a top site (hexagonal slab side view) | projection along Cartesian y puts the (1/3,2/3) column over the (0,0) column | view along the a vector (screen = y, z, x) and assert which column lies under the adsorbate (2026-12-10, Nb4C3) |

## Verification
- Render one structure first and compare it side by side with the user's reference (colours, H/C/O size ratio, highlight) before rendering the rest.
- PNG width = round(width_mm / 25.4 × dpi); EPS passes `gs -sDEVICE=nullpage`.
- Round-trip check: rasterise the EPS back at the same dpi and compare with the PNG (mean difference ≈ 0).
- The user opens one `.vesta` to confirm (VESTA is not available on the cluster).
