#!/usr/bin/env python3
"""Extract energy, volume and virial of every ionic step from VASP outputs into one small .csv.gz.

Reads OUTCAR / OUTCAR.gz (or vasprun.xml when a folder has no OUTCAR), also inside *.tar.gz archives.
Virial columns are the OUTCAR "Total" row in eV (xx yy zz xy yz zx), the DeePMD sign convention.
Standard library only (python >= 3.6).  Usage: extract_virial.py ROOT [ROOT...] -o virial.csv.gz
"""
import argparse, csv, gzip, io, os, re, sys, tarfile
import xml.etree.ElementTree as ET


def from_outcar(lines):
    vol = virial = None
    for line in lines:
        if "volume of cell" in line:
            vol = float(line.split()[-1])
        elif line.startswith("  Total ") and len(line.split()) == 7:
            try:
                virial = [float(x) for x in line.split()[1:]]
            except ValueError:
                virial = None
        elif "energy  without entropy=" in line and virial is not None:
            yield float(line.split()[-1]), vol, virial
            virial = None


def from_vasprun(handle):
    for _, el in ET.iterparse(handle):
        if el.tag != "calculation":
            continue
        s = el.find("varray[@name='stress']")
        e = el.findall("energy/i[@name='e_0_energy']")
        v = el.find("structure/crystal/i[@name='volume']")
        if s is not None and e and v is not None:
            t = [[float(x) for x in row.text.split()] for row in s]
            k = float(v.text) / 1602.176634
            yield float(e[-1].text), float(v.text), [k * t[i][j] for i, j in ((0, 0), (1, 1), (2, 2), (0, 1), (1, 2), (2, 0))]
        el.clear()


def parse(name, handle):
    if name.endswith(".gz"):
        handle = gzip.GzipFile(fileobj=handle)
    if os.path.basename(name).startswith("OUTCAR"):
        return from_outcar(io.TextIOWrapper(handle, errors="replace"))
    return from_vasprun(handle)


def sources(root):
    for d, _, files in os.walk(root):
        out = [f for f in files if f in ("OUTCAR", "OUTCAR.gz")]
        for f in out or [f for f in files if f in ("vasprun.xml", "vasprun.xml.gz")]:
            path = os.path.join(d, f)
            yield path, lambda p=path: open(p, "rb")
        for f in files:
            if f.endswith((".tar.gz", ".tgz")):
                try:
                    with tarfile.open(os.path.join(d, f)) as tar:
                        for m in tar:
                            if m.isfile() and os.path.basename(m.name) in ("OUTCAR", "OUTCAR.gz", "vasprun.xml"):
                                yield os.path.join(d, f) + "::" + m.name, lambda m=m, t=tar: t.extractfile(m)
                except (tarfile.TarError, OSError) as err:
                    print("skip archive", f, err, file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("roots", nargs="+")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    files = rows = bad = 0
    with gzip.open(a.out, "wt", newline="") as fh:
        w = csv.writer(fh)
        w.writerow("path step energy volume xx yy zz xy yz zx".split())
        for root in a.roots:
            for path, opener in sources(root):
                try:
                    with opener() as handle:
                        for step, (e, vol, vir) in enumerate(parse(path.split("::")[-1], handle)):
                            w.writerow([path, step, "%.8f" % e, vol] + ["%.6f" % x for x in vir])
                            rows += 1
                    files += 1
                except Exception as err:  # truncated or broken output: report and go on
                    bad += 1
                    print("skip", path, err, file=sys.stderr)
    print("files read: %d  unreadable: %d  ionic steps written: %d -> %s" % (files, bad, rows, a.out))


if __name__ == "__main__":
    main()
