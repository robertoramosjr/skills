
## 2026-12-16 — `WFN_RESTART_FILE_NAME` pertence a `&DFT`, não a `&SCF`
`[ABORT] found an unknown keyword WFN_RESTART_FILE_NAME in section SCF` (bohr 367633, input_parsing.F:253). Usar `SCF_GUESS RESTART` em `&SCF` e `WFN_RESTART_FILE_NAME <arq>` diretamente em `&DFT`.
