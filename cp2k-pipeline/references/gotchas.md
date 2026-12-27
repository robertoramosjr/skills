
## 2026-12-16 — `WFN_RESTART_FILE_NAME` pertence a `&DFT`, não a `&SCF`
`[ABORT] found an unknown keyword WFN_RESTART_FILE_NAME in section SCF` (bohr 367633, input_parsing.F:253). Usar `SCF_GUESS RESTART` em `&SCF` e `WFN_RESTART_FILE_NAME <arq>` diretamente em `&DFT`.

## 2026-12-17 — SCF de radical (UKS, dubleto) com smearing: cortar ALPHA do Broyden não resolve; não reusar o `.wfn` de um SCF que derivou
`trans_mol` (meia-ponte –SH trans, tiil, bohr 367605/367634): ALPHA 0.1 e 0.05 deram a mesma assinatura (resíduo ~2e-4 e platô em ~100–600 passos, depois deriva para 1e-2 e a energia vaga ~5e-2 Ha) → `SCF run NOT converged` aos 1500. A amplitude do mixing não é a causa (hipótese: 3p do S quase degenerados + ocupação fracionária sob FERMI_DIRAC 300 K + histórico ruim do Broyden). O `-RESTART.wfn` gravado ao fim do SCF que derivou é pior que o start inicial; guardar o `.wfn` do platô, não o do último passo. Antes de trocar para OT conferir `Electronic entropic energy` do par (cis tinha −TS = −45 meV): OT fixa estado inteiro e muda a física frente ao irmão com smearing.

- **2026-12-19:** `FIXED_MAGNETIC_MOMENT` pertence a `&SCF/&SMEAR`, não a `&DFT` (abort "unknown keyword in section DFT", bohr 367681).

## 2026-12-19 — resubmeter na mesma pasta: `.out` antigo faz o job "terminar ok" sem rodar
Função `step()` que pula quando já há `PROGRAM ENDED` no `.out` (bohr 367687, `cis_mol`): o job saiu sem rodar o CP2K e o critério por texto deu ok no arquivo de 4 dias antes. Ao refazer um cálculo com input alterado, mover antes `.out`/`.wfn`/`.pdos`/`.dos` do mesmo PROJECT e incluir no critério uma linha que só o run novo imprime (ex.: `Fixed magnetic moment set to:`).

## 2026-12-20 — NEGF com 40 ranks MPI estoura a memória do nó (SIGKILL sem mensagem do CP2K)
Ponte Au–azo–Au (100 átomos, 22×22×86,6 Å, `NPROC_POINT 1`, bohr 367691): o DFT do contato convergiu e o job morreu logo depois, `KILLED BY SIGNAL: 9` em todos os ranks, nó de 214 GB. Watchdog não dispara. Tentativa (367694, resultado ainda pendente): 10 MPI × 4 OpenMP (`I_MPI_PIN_DOMAIN=omp`, `mpirun -np 10`). Ao resubmeter, mover o `.out` antigo.

## 2026-12-20 — Bohr multi-nó: `shm:ofa` não existe no Intel MPI 2021.10
Usar `I_MPI_FABRICS=shm:ofi` (teste de 2 ranks no login: "shm:ofa fabric is unknown or has been removed"). `mpirun hostname` não chama `MPI_Init` e não valida o fabric; usar `IMB-MPI1`. `I_MPI_HYDRA_BOOTSTRAP=pbsdsh` falhou no nó remoto (367698, `unable to run bstrap_proxy`); alternativa `rsh` + `I_MPI_HYDRA_BOOTSTRAP_EXEC=/opt/pbs/bin/pbs_tmrsh` em teste (367699).

## 2026-12-20 — NEGF: `double free or corruption` em `simpsonrule_release` (CP2K 2026.2)
Dois contatos de Au iguais com `REFINE_FERMI_LEVEL` em bias zero saíram com E_F diferentes (8 meV), o que liga a integral fora do equilíbrio (`negf_add_rho_nonequiv`); ela não converge em `INTEGRATION_MAX_POINTS` e o release libera duas vezes as matrizes compartilhadas entre subintervalos (bohr 367701, SIGNAL 6, após o passo 2 do V shift). Contorno: mesmo `FERMI_LEVEL` [hartree] explícito nos dois `&CONTACT`, sem `REFINE_FERMI_LEVEL` (367702, resultado ainda pendente). Só tirar o REFINE não basta: o código continua calculando E_F por contato. Usar `ulimit -c 0` (cores de ~7 GB).

## 2026-12-20 — NEGF: `FROM_ENERGY`/`TILL_ENERGY` de `&TRANSMISSION`/`&DOS` são absolutas
Não são relativas ao E_F (`negf_print_transmission`, CP2K 2026.2). Au tem E_F ≈ −4,7 eV: centrar a janela no E_F do contato antes de submeter (ponte Au–azo: −7,73 a −1,73 eV).

## 2026-12-25 — CI-NEB: `PROGRAM ENDED` não prova convergência; DIIS com `NO_LS` pode virar SD de passo fixo
`&BAND` encerra normalmente ao esgotar `MAX_STEPS`: conferir a última linha `MAX FORCE ... ( NO)`. Com `OPT_TYPE DIIS`, `NO_LS T` e `STEPSIZE 0.5`, só 4 de 65 passos foram DIIS (conferir `BAND TYPE OPTIMIZATION = SD|DIIS`) e a força voltou a subir (bohr 367764). Conferir também a geometria imagem a imagem (ângulos/diedro nos `.restart`): a banda pode saltar a sela (azo: diedro C-N-N-C 15°→163° entre vizinhas, sem C-N-N linear).

## 2026-12-27 — Retomada de NEB: `&EXT_RESTART` é seção de topo e precisa de `RESTART_BAND`
Dentro de `&MOTION` aborta (`unknown subsection EXT_RESTART`). Com `RESTART_DEFAULT .FALSE.` e sem `RESTART_BAND` passa no parser e recomeça a banda dos `img_*.xyz` sem erro. Forma validada: `RESTART_FILE_NAME` + `RESTART_BAND`; conferir `BAND CALCULATION` em "RESTARTED QUANTITIES". O contador de passos recomeça em 1 a cada execução: `CI_NEB%NSTEPS_IT` e `&DIIS MAX_STEPS` valem por execução (CI só com passo > NSTEPS_IT). Convergência imprime `BAND TASK COMPLETED` (não `NEB converged`).
