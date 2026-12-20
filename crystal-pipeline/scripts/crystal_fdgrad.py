#!/usr/bin/env python3
"""crystal_fdgrad.py NUM.out [--step 0.001] [--check COMPARE.txt]

Gradiente de F (Mermin) por diferenca finita central a partir das energias de um
NUMGRATO (CRYSTAL), na mesma convencao de compare_grad.py:
  - o NUMGRATO gera 2N+1 SCFs: ponto central, depois (+h, -h) por coordenada;
  - g_i = -(F(+h_i) - F(-h_i)) / (2 h).

Uso no driver: importar `fd_gradient_F` e `read_F_energies` (o driver le as
energias de cada SCF e monta o gradiente sem reimplementar a convencao).
Sem --check, imprime a coluna F em Ha/bohr.
"""
import re
import sys

STEP = 0.001
_F_RE = r"FREE ENERGY\s+\(F\)\s+(-?\d\.\d+E[+-]\d+)"
_E_RE = r"\n ENERGY\s+\(E\)\s+(-?\d\.\d+E[+-]\d+)"


def read_F_energies(txt):
    """Lista de F (Ha), na ordem das SCFs do NUMGRATO."""
    return [float(x) for x in re.findall(_F_RE, txt)]


def read_E_energies(txt):
    """Lista de E (Ha), na ordem das SCFs do NUMGRATO."""
    return [float(x) for x in re.findall(_E_RE, txt)]


def fd_gradient_F(F, n_coord, step=STEP):
    """Gradiente (n_coord,) por diferenca central; exige len(F) == 2*n_coord+1."""
    if len(F) != 2 * n_coord + 1:
        raise ValueError("esperado %d SCFs, lidas %d" % (2 * n_coord + 1, len(F)))
    return [-(F[2 * i + 1] - F[2 * i + 2]) / (2.0 * step) for i in range(n_coord)]


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    path = argv[0]
    step = STEP
    check = None
    if "--step" in argv:
        step = float(argv[argv.index("--step") + 1])
    if "--check" in argv:
        check = argv[argv.index("--check") + 1]
    txt = open(path, errors="replace").read()
    F = read_F_energies(txt)
    if len(F) % 2 == 0:
        sys.exit("FAIL: numero par de energias F (%d); esperado 2N+1" % len(F))
    n = (len(F) - 1) // 2
    g = fd_gradient_F(F, n, step)
    if check is None:
        for i, v in enumerate(g):
            print("%5d %14.6e" % (i + 1, v))
        return 0
    # compare.txt: coord, impresso, E, F, E0, analitico -> F e a 4a coluna
    ref = []
    for line in open(check):
        p = line.split()
        if len(p) == 6 and p[0].isdigit():
            ref.append(float(p[3]))
    if len(ref) != n:
        sys.exit("FAIL: %d coordenadas no compare.txt, %d no output" % (len(ref), n))
    d = [a - b for a, b in zip(g, ref)]
    mx = max(abs(x) for x in d)
    rms = (sum(x * x for x in d) / n) ** 0.5
    print("F-driver x compare.txt(F): max|d| = %.2e  RMS = %.2e" % (mx, rms))
    return 0 if mx < 1e-8 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
