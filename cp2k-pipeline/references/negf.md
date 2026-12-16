# NEGF no CP2K (movido do cofre azo-au-bridge, 2026-12-14)

## Receita NEGF (do regtest H28; manual `&NEGF` L49297)
- `&GLOBAL RUN_TYPE NEGF` + bloco `&NEGF` + um `&FORCE_EVAL` do dispositivo inteiro, átomos rotulados por fragmento (`MOLNAME`/coluna 5 do `&COORD`).
- Cada `&CONTACT`: `&BULK_REGION` com 2 `&CELL` idênticas (bloco-matriz igual) + `&SCREENING_REGION` (camada entre contato e espalhamento); alternativa: `FORCE_EVAL_SECTION` com FORCE_EVAL separado do eletrodo (regtest-negf-2, k-points). `&SCATTERING_REGION` = molécula + pontas.
- Para Au: contatos semi-infinitos exigem ≥2 células periódicas do eletrodo ao longo de z; Fermi automático (`REFINE_FERMI_LEVEL`) ou fixo; `&PRINT&TRANSMISSION` dá T(E) em unidades de G0.
- Pitfalls: `OMP_NUM_THREADS=1` no login (oversubscreveu 11 min de CPU em 110 s); `module load` dentro de pipe não vale (subshell); `PERIODIC xyz` no `&POISSON` do regtest.

- NEGF validado também na Bohr (CP2K 2026.2, 2026-12-16): regtest H28 reproduz a access (|ΔT| ≤ 1,2e-8 em 401 pontos). Nessa versão o `&PDOS` do regtest antigo em `&PRINT` aborta.
