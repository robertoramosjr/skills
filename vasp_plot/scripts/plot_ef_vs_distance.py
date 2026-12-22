#!/usr/bin/env python3
"""Ef vs distância Nd–V_Ag. Duas distâncias por estrutura (d1, d2): marcador cheio = d1,
vazado = d2, segmento fino unindo os dois. Uso: plot_ef_vs_distance.py ef_vs_distance.csv [saida_sem_ext]"""
import sys, csv
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

src = sys.argv[1] if len(sys.argv) > 1 else "ef_vs_distance.csv"
out = sys.argv[2] if len(sys.argv) > 2 else src.rsplit(".", 1)[0]
rows = list(csv.DictReader(open(src)))
f = lambda r, k: float(r[k])

plt.rcParams.update({"font.family": "serif", "mathtext.fontset": "dejavuserif",
                     "xtick.direction": "in", "ytick.direction": "in", "font.size": 10})
fig, ax = plt.subplots(figsize=(3.4, 2.8))
c = "#000000"  # Origin sequence (black, red, blue, magenta)
for r in rows:
    d1, d2, ef = f(r, "d1_A"), f(r, "d2_A"), f(r, "Ef_eV")
    if abs(d2 - d1) > 0.01:
        ax.plot([d1, d2], [ef, ef], "-", color=c, lw=0.8, zorder=1)
        ax.plot(d2, ef, "o", mfc="white", mec=c, color=c, ms=5, zorder=2)
    ax.plot(d1, ef, "o", color=c, ms=5, zorder=3)
ax.set_xlabel(r"$d$(Nd$-V_{\rm Ag}$) (Å)")
ax.set_ylabel(r"$E_f$ (eV)")
e0 = min(f(r, "Ef_eV") for r in rows)
ax2 = ax.twinx()
lo, hi = ax.get_ylim()
ax2.set_ylim(lo - e0, hi - e0)
ax2.set_ylabel(r"$\Delta E$ (eV)")
ax2.tick_params(direction="in")
ax.plot([], [], "o", color=c, label="$d_1$ (shorter)")
ax.plot([], [], "o", mfc="white", mec=c, label="$d_2$ (longer)")
ax.legend(frameon=False, loc="lower right", fontsize=10, handletextpad=0.3)
fig.tight_layout()
fig.savefig(out + ".png", dpi=300)
fig.savefig(out + ".eps")
