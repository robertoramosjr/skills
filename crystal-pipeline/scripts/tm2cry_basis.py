#!/usr/bin/env python3
"""tm2cry_basis.py -- convert a TURBOMOLE library basis (basen/<el>) to the CRYSTAL basis-set format
(Z NSHELL; '0 L NG CHE 1.0'), dropping uncontracted primitives with exponent < cutoff (default 0.1).

Reuses read_library/expand from ~/work_turbomole/scripts/prune_basis.py.
Valence charge CHE is assigned by aufbau: the first n_l contracted shells of each angular momentum
receive the occupation of the valence config (see VALENCE); the others get 0.
Ag: Z=247 (ECP28, 19 valence e); the ECP block is copied verbatim from an existing CRYSTAL basis file
(--ecp-from, e.g. relatorio_b3lyp/inputs/basis_Ag.txt): all lines between the 'Z NSHELL' header and the
first shell header.

Usage:
  tm2cry_basis.py --element ag --basis def2-TZVP --cutoff 0.1 --ecp-from basis_Ag.txt -o Ag_def2-TZVP-p01.basis
"""
import argparse, os, sys, importlib.util
from pathlib import Path

PRUNE = os.path.expanduser("~/work_turbomole/scripts/prune_basis.py")
spec = importlib.util.spec_from_file_location("prune_basis", PRUNE)
pb = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pb)

# element -> (CRYSTAL Z, {l: [occupations of the first shells]}), valence only (Ag: ECP28)
VALENCE = {
    "ag": (247, {"s": [2, 1], "p": [6], "d": [10]}),
    "se": (34, {"s": [2, 2, 2, 2], "p": [6, 6, 4], "d": [10]}),
    "o": (8, {"s": [2, 2], "p": [4]}),
}
LCODE = {"s": 0, "p": 2, "d": 3, "f": 4, "g": 5}  # CRYSTAL: 0=s, 1=sp, 2=p, 3=d, 4=f


def convert(el, basis, cutoff, basen, ecp_from=None):
    z, occ = VALENCE[el]
    lib = pb.read_library(Path(basen) / el)
    shells = pb.expand(f"{el} {basis}", lib)
    keep = [s for s in shells if not (len(s[1]) == 1 and s[1][0][0] < cutoff)]
    dropped = [(l, p[0][0]) for l, p in shells if (l, p) not in keep]
    order = {l: i for i, l in enumerate("spdfg")}
    keep.sort(key=lambda s: order[s[0]])  # stable: l ascending
    seen, out_sh = {}, []
    for l, prims in keep:
        k = seen.get(l, 0)
        seen[l] = k + 1
        che = occ.get(l, [])[k] if k < len(occ.get(l, [])) else 0
        out_sh.append((l, prims, che))
    tot = sum(c for _, _, c in out_sh)
    nval = sum(sum(v) for v in occ.values())
    if tot != nval:
        sys.exit(f"{el}: charge {tot} != valence {nval} (not enough shells for aufbau)")
    lines = [f"{z} {len(out_sh)}"]
    if ecp_from:
        txt = Path(ecp_from).read_text().splitlines()
        j = 1
        while not (len(txt[j].split()) == 5 and txt[j].split()[0] == "0"):
            j += 1
        lines += txt[1:j]
    for l, prims, che in out_sh:
        lines.append(f"0 {LCODE[l]} {len(prims)} {float(che)} 1.0")
        # single primitive: coefficient is irrelevant after normalisation, write 1.0 (as in pob)
        lines += [f"{e:.10f} {(1.0 if len(prims) == 1 else c):20.12f}" for e, c in prims]
    return lines, dropped, out_sh


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--element", required=True)
    ap.add_argument("--basis", default="def2-TZVP")
    ap.add_argument("--cutoff", type=float, default=0.1)
    ap.add_argument("--basen", default=os.path.join(os.environ.get("TURBODIR", os.path.expanduser("~/software/TURBOMOLE")), "basen"))
    ap.add_argument("--ecp-from")
    ap.add_argument("-o", "--output", required=True)
    a = ap.parse_args()
    el = a.element.lower()
    lines, dropped, sh = convert(el, a.basis, a.cutoff, a.basen, a.ecp_from)
    Path(a.output).write_text("\n".join(lines) + "\n")
    cnt = "".join(f"{sum(1 for x in sh if x[0]==l)}{l}" for l in "spdfg" if any(x[0] == l for x in sh))
    print(f"{el}: {len(sh)} shells ({cnt}); removed " + (", ".join(f"{l}({e:.4g})" for l, e in dropped) or "none") + f" -> {a.output}")


if __name__ == "__main__":
    main()
