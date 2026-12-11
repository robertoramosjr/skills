"""Tests for the cry_input.py extensions (D3, SMEAR, BROYDEN, ATOMSPIN, 2D nets). Run: pytest -q"""
import subprocess, sys
from pathlib import Path

HERE = Path(__file__).parent
SCRIPT = HERE.parent / "cry_input.py"
GEO3D = HERE / "data" / "max_p63mmc.crygeo"
GEO2D = HERE / "data" / "m4c3_2d_fort.34"

GEO3D.write_text("CRYSTAL\n0 0 0\n194\n2.93100000 22.71920000\n5\n"
                 "23 0.333333333333 0.666666666667 0.445600000000\n23 0.0 0.0 0.345200000000\n"
                 "13 0.333333333333 0.666666666667 0.25\n6 0.0 0.0 0.5\n6 0.666666666667 0.333333333333 0.3954\n")


def deck(tmp_path, *extra, geom=GEO3D, mode="sp", k=("12", "12", "2")):
    cmd = [sys.executable, str(SCRIPT), "--geom", str(geom), "--root", str(tmp_path), "--name", "t",
           "--mode", mode, "--basisset", "POB-TZVP-REV2", *extra]
    if mode != "kconv":
        cmd += ["--k", *k]
    r = subprocess.run(cmd, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r, (tmp_path / "t" / "INPUT").read_text() if mode != "kconv" else ""


def test_hse06_d3_keyword(tmp_path):
    _, d = deck(tmp_path, "--func", "HSE06", "--disp", "d3")
    assert "\nHSE06-D3\n" in d


def test_pbe_d3_standalone(tmp_path):
    _, d = deck(tmp_path, "--func", "PBE", "--disp", "d3")
    assert "\nPBE-D3\n" in d and "EXCHANGE" not in d


def test_d3_unsupported_functional_fails(tmp_path):
    r = subprocess.run([sys.executable, str(SCRIPT), "--geom", str(GEO3D), "--root", str(tmp_path), "--name", "t",
                        "--mode", "sp", "--basisset", "POB-TZVP-REV2", "--func", "PBESOL0", "--disp", "d3",
                        "--k", "4", "4", "4"], capture_output=True, text=True)
    assert r.returncode != 0 and "D3" in r.stderr


def test_smear_line(tmp_path):
    _, d = deck(tmp_path, "--func", "PBE", "--smear", "0.001")
    assert "\nSMEAR\n0.001\n" in d


def test_broyden_line(tmp_path):
    _, d = deck(tmp_path, "--func", "PBE", "--broyden", "0.0001 50 2")
    assert "\nBROYDEN\n0.0001 50 2\n" in d


def test_atomspin_lines(tmp_path):
    _, d = deck(tmp_path, "--func", "PBE", "--spin", "--atomspin", "1 1 2 1 3 -1")
    assert "\nATOMSPIN\n3\n1 1 2 1 3 -1\n" in d and "\nSPIN\n" in d


def test_2d_isotropic_shrink(tmp_path):
    _, d = deck(tmp_path, "--func", "PBE", geom=GEO2D, k=("12", "12", "1"))
    assert "\nSHRINK\n12 24\n" in d and "NOSYMADA" not in d


def test_kconv_2d_n3_is_1(tmp_path):
    r, _ = deck(tmp_path, "--func", "PBE", geom=GEO2D, mode="kconv")
    meshes = [l.split()[1] for l in (tmp_path / "t" / "kmesh_map.txt").read_text().splitlines()[1:]]
    assert meshes and all(m.endswith("x1") for m in meshes)


def test_numgrad_and_printforces(tmp_path):
    _, d = deck(tmp_path, "--func", "PBE", "--smear", "0.0003", "--numgrad", "atoms", "--printforces", mode="atomopt")
    assert "\nATOMONLY\n" in d and "\nNUMGRATO\n" in d and "\nPRINTFORCES\n" in d
    assert d.index("NUMGRATO") < d.index("ENDOPT")
    assert d.count("OPTGEOM") == 1 and d.count("ATOMONLY") == 1
