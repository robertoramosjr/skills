#!/usr/bin/env python3
"""E_f vs Delta mu_O (1D) for Nd-doped Ag2CrO4, Ag-rich and Ag-poor limits.

Input: a CSV with columns kind,name,E_eV,n_fu,extra
  kind = ref   -> name in {Ag,Cr,Nd,O2,Ag2CrO4,Ag2O,Cr2O3,Nd2O3}; E_eV total energy of the cell,
                  n_fu = formula units (or atoms for elements, molecules for O2) in the cell
  kind = defect-> name label; E_eV = E_f at elemental reservoirs (mu = mu^0);
                  extra = "dAg:dNd" atoms removed/added (e.g. "1:1" for Nd_Ag, "3:1" for Nd+2V_Ag)
Chemical-potential model (Delta mu relative to Ag metal, Cr metal, Nd metal, 1/2 O2):
  host:  2 dAg + dCr + 4 dO = dH(Ag2CrO4)
  Ag-rich: dAg = min(0, (dH(Ag2O) - dO)/2)          (Ag metal or Ag2O coexistence)
  Ag-poor: dCr = (dH(Cr2O3) - 3 dO)/2, dAg from host (Cr2O3 coexistence)
  Nd:    dNd = (dH(Nd2O3) - 3 dO)/2                 (Nd2O3 precipitation, maximum Nd)
  dO range: from the Cr2O3 + Ag limit (both lines meet) up to 0 (O2).
Competing phases AgCrO2, CrO2 and NdCrO3 (2026-11-14, job 1937326) enter automatically when present in the CSV as
ref rows (n_fu = formula units in the cell); each adds a linear bound on dAg (see lower/upper bounds below).
CrO3, AgCr3O8, Ag3O4 and NdCrO4 (2026-11-17, job 1943717) enter the same way; Ag3O4 bounds dAg from above
(3 dAg + 4 dO <= dH), the others from below. Ag2Cr2O7 (lower bound on dAg: 2 dAg + 2 dCr + 7 dO <= dH) and C-type
Nd2O3 (ref row "Nd2O3_C", extra Nd-solubility bound dNd <= (dH - 3 dO)/2) enter the same way (2026-11-25, GPU jobs 1951434).
Dopant model (default since 2026-11-17): the host region (dO, dAg) is bounded only by the Ag-Cr-O phases, and
dNd = min over the Nd solubility-limiting phases {Nd2O3, NdCrO3, NdCrO4} at each (dO, dAg), with dCr from the host.
(With NdCrO4, fixing dNd at Nd2O3 coexistence leaves no region at all: Nd2O3 + host -> NdCrO4.)
--legacy restores the 2026-11-14 model: dNd from Nd2O3 only, NdCrO3/NdCrO4 as bounds on dAg.
E_f(dO) = E_f^0 + nAg*dAg - nNd*dNd.
Usage: plot_ef_vs_dmuO.py ef_vs_dmuO.csv [out_without_ext] [--o2corr 1.36]
  --o2corr X adds X eV to E(O2) (PBE O2 overbinding; Wang, Maxisch, Ceder, PRB 73, 195107 (2006): 1.36 eV/O2),
  i.e. mu_O^0 rises by X/2 and every oxide dH_f becomes more negative by n_O*X/2.
"""
import sys, csv
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

args = sys.argv[1:]
o2corr = 0.0
legacy = "--legacy" in args
if legacy:
    args.remove("--legacy")
if "--o2corr" in args:
    k = args.index("--o2corr"); o2corr = float(args[k + 1]); del args[k:k + 2]
src = args[0] if len(args) > 0 else "ef_vs_dmuO.csv"
out = args[1] if len(args) > 1 else src.rsplit(".", 1)[0]
rows = list(csv.DictReader(open(src)))
ref = {r["name"]: float(r["E_eV"]) / float(r["n_fu"]) for r in rows if r["kind"] == "ref"}
defects = [r for r in rows if r["kind"] == "defect"]

mu0 = {"Ag": ref["Ag"], "Cr": ref["Cr"], "Nd": ref["Nd"], "O": (ref["O2"] + o2corr) / 2}
dH = {
    "Ag2CrO4": ref["Ag2CrO4"] - (2 * mu0["Ag"] + mu0["Cr"] + 4 * mu0["O"]),
    "Ag2O": ref["Ag2O"] - (2 * mu0["Ag"] + mu0["O"]),
    "Cr2O3": ref["Cr2O3"] - (2 * mu0["Cr"] + 3 * mu0["O"]),
    "Nd2O3": ref["Nd2O3"] - (2 * mu0["Nd"] + 3 * mu0["O"]),
}


COMP = {"AgCrO2": {"Ag": 1, "Cr": 1, "O": 2}, "CrO2": {"Cr": 1, "O": 2}, "NdCrO3": {"Nd": 1, "Cr": 1, "O": 3},
        "CrO3": {"Cr": 1, "O": 3}, "AgCr3O8": {"Ag": 1, "Cr": 3, "O": 8}, "Ag3O4": {"Ag": 3, "O": 4},
        "NdCrO4": {"Nd": 1, "Cr": 1, "O": 4}, "Ag2Cr2O7": {"Ag": 2, "Cr": 2, "O": 7},
        "Nd2O3_C": {"Nd": 2, "O": 3}}
for k, comp in COMP.items():
    if k in ref:
        dH[k] = ref[k] - sum(n * mu0[e] for e, n in comp.items())


def dNd2O3(x):
    return (dH["Nd2O3"] - 3 * x) / 2


def nd_bounds(x, a):
    """Upper bounds on dNd at (dO=x, dAg=a); dCr = dH(host) - 2a - 4x."""
    dCr = dH["Ag2CrO4"] - 2 * a - 4 * x
    b = {"Nd2O3": dNd2O3(x) + 0 * a}
    if "Nd2O3_C" in dH:
        b["Nd2O3_C"] = (dH["Nd2O3_C"] - 3 * x) / 2 + 0 * a
    if "NdCrO3" in dH:
        b["NdCrO3"] = dH["NdCrO3"] - dCr - 3 * x
    if "NdCrO4" in dH:
        b["NdCrO4"] = dH["NdCrO4"] - dCr - 4 * x
    return b


def dNd(x, a):
    if legacy:
        return dNd2O3(x) + 0 * a
    return np.min(np.array(list(nd_bounds(x, a).values())), axis=0)


def nd_phase(x, a):
    if legacy:
        return "Nd2O3"
    b = nd_bounds(x, a)
    return min(b, key=lambda k: float(b[k]))


def lower_bounds(x):
    h = dH["Ag2CrO4"]
    lo = {"Cr2O3": (2 * h - dH["Cr2O3"] - 5 * x) / 4}
    if "AgCrO2" in dH:
        lo["AgCrO2"] = h - dH["AgCrO2"] - 2 * x
    if "CrO2" in dH:
        lo["CrO2"] = (h - dH["CrO2"] - 2 * x) / 2
    if "CrO3" in dH:
        lo["CrO3"] = (h - dH["CrO3"] - x) / 2
    if "Ag2Cr2O7" in dH:
        lo["Ag2Cr2O7"] = (2 * h - dH["Ag2Cr2O7"] - x) / 2
    if "AgCr3O8" in dH:
        lo["AgCr3O8"] = (3 * h - dH["AgCr3O8"] - 4 * x) / 5
    if legacy:
        if "NdCrO3" in dH:
            lo["NdCrO3"] = (dNd2O3(x) + h - x - dH["NdCrO3"]) / 2
        if "NdCrO4" in dH:
            lo["NdCrO4"] = (dNd2O3(x) + h - dH["NdCrO4"]) / 2
    return lo


def upper_bounds(x):
    up = {"Ag": 0.0 * x, "Ag2O": (dH["Ag2O"] - x) / 2}
    if "Ag3O4" in dH:
        up["Ag3O4"] = (dH["Ag3O4"] - 4 * x) / 3
    return up


def dAg_bounds(x):
    """(lower, upper) bound on dAg at dO = x."""
    return (np.max(np.array(list(lower_bounds(x).values())), axis=0),
            np.min(np.array(list(upper_bounds(x).values())), axis=0))


def limiting(x):
    lo, up = lower_bounds(x), upper_bounds(x)
    a_lo, a_up = max(lo.values()), min(up.values())
    return (max(lo, key=lambda k: float(lo[k])), min(up, key=lambda k: float(up[k])),
            nd_phase(x, a_lo), nd_phase(x, a_up))


def dAg_rich(x):
    return dAg_bounds(x)[1]


def dAg_poor(x):
    return dAg_bounds(x)[0]


# lower dO bound: smallest dO where the Ag-poor bound still lies below the Ag-rich one
_g = np.linspace(-4.0, 0.0, 400001)
_lo, _up = dAg_bounds(_g)
if not np.any(_lo <= _up + 1e-9):
    sys.exit("empty stability region (host unstable against the competing phases)")
_ok = _g[_lo <= _up + 1e-9]
xmin, xmax = _ok[0], _ok[-1]   # xmax < 0 when an O-rich phase (e.g. Ag3O4) closes the region
x = np.linspace(xmin, xmax, 400)

print("model:", "legacy (dNd from Nd2O3)" if legacy else "dopant (dNd = min over Nd2O3, NdCrO3, NdCrO4)")
print(f"O2 correction: {o2corr} eV/O2")
print("mu0 (eV):", {k: round(v, 4) for k, v in mu0.items()})
print("dH (eV/f.u.):", {k: round(v, 3) for k, v in dH.items()})
print(f"dO range: {xmin:.3f} .. {xmax:.3f} ; Ag2O kink at dO = {dH['Ag2O']:.3f}")
_prev = None
for xx in np.linspace(xmin, xmax, 4001):
    cur = limiting(xx)
    if cur != _prev:
        print(f"  from dO = {xx:+.3f}: Ag-poor {cur[0]} (Nd: {cur[2]}), Ag-rich {cur[1]} (Nd: {cur[3]})"
              f"  dAg {dAg_poor(xx):+.3f}..{dAg_rich(xx):+.3f}")
        _prev = cur
for lab, f in (("Ag-rich", dAg_rich), ("Ag-poor", dAg_poor)):
    nd = dNd(x, f(x))
    print(f"dNd {lab}: {nd[0]:+.3f} (dO={xmin:.3f}) .. {nd[-1]:+.3f} (dO=xmax); range {nd.min():+.3f}..{nd.max():+.3f}")
res = {}
for r in defects:
    nAg, nNd = map(float, r["extra"].split(":"))
    e0 = float(r["E_eV"])
    for lab, f in (("Ag-rich", dAg_rich), ("Ag-poor", dAg_poor)):
        ef = e0 + nAg * f(x) - nNd * dNd(x, f(x))
        res[(r["name"], lab)] = ef
        print(f"{r['name']:>12s} {lab}: Ef({xmin:.3f}) = {ef[0]:+.3f}, Ef(xmax) = {ef[-1]:+.3f}, range {ef.min():+.3f}..{ef.max():+.3f}")
if len(defects) == 2:
    for lab in ("Ag-rich", "Ag-poor"):
        adv = res[(defects[0]["name"], lab)] - res[(defects[1]["name"], lab)]
        print(f"advantage {lab}: {adv[0]:.3f} (dO={xmin:.3f}) .. {adv[-1]:.3f} (dO=xmax); range {adv.min():.3f}..{adv.max():.3f}")

plt.rcParams.update({"font.family": "serif", "mathtext.fontset": "dejavuserif",
                     "xtick.direction": "in", "ytick.direction": "in", "font.size": 10})
fig, ax = plt.subplots(figsize=(3.4, 2.8))
colors = ["#000000", "#FF0000", "#0000FF", "#FF00FF"]  # Origin sequence
for c, r in zip(colors, defects):
    nAg, nNd = map(float, r["extra"].split(":"))
    e0 = float(r["E_eV"])
    ax.plot(x, e0 + nAg * dAg_rich(x) - nNd * dNd(x, dAg_rich(x)), "-", color=c, lw=1.4, label=r["name"])
    ax.plot(x, e0 + nAg * dAg_poor(x) - nNd * dNd(x, dAg_poor(x)), "--", color=c, lw=1.4)
ax.axhline(0, color="0.5", lw=0.6, zorder=0)
ax.axvline(dH["Ag2O"], color="0.6", lw=0.6, ls=":", zorder=0)
ax.set_xlim(xmin, xmax)
ax.set_xlabel(r"$\Delta\mu_{\rm O}$ (eV)")
ax.set_ylabel(r"$E_f$ (eV)")
ax.plot([], [], "-", color="0.55", lw=1.2, label="Ag-rich")
ax.plot([], [], "--", color="0.55", lw=1.2, label="Ag-poor")
ax.legend(frameon=False, fontsize=8, loc="center left", handlelength=1.8, handletextpad=0.4)
fig.tight_layout()
fig.savefig(out + ".png", dpi=300)
fig.savefig(out + ".eps")
