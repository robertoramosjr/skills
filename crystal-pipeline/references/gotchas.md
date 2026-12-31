# CRYSTAL23 — fatos verificados e armadilhas

Cada item tem data e fonte (run real ou página do manual). Lição nova entra aqui, com data.

## 1. Máquina (harpia)

- `module load modmat/crystal/23.1.0.1` → `CRY23_ROOT=/home/hpc/software/crystal/23.1.0.1`. Binários: `bin/Linux-ifort_i64_omp/v1.0.1/{crystalOMP,PcrystalOMP,properties,Pproperties}` e `bin/Linux-ifort_i64/v1.0.1/{crystal,Pcrystal,properties,Pproperties}` (2026-11-17).
- Precisa de `export LD_LIBRARY_PATH=/opt/intel/oneapi/compiler/2026.2/lib:$LD_LIBRARY_PATH` (runtime Intel), herdado do `~/work_crystal/scripts/job_crystal.sh` do usuário (2026-11-17).
- RAM 900 MB/CPU (`DefMemPerCPU=900`): 48 CPUs → `--mem=43200M`. Partição `par48a`, até 3 d.
- **Topologia (2026-11-17):** 1 nó, 2 sockets × 32 núcleos × 2 hyperthreads = 128 CPUs Slurm; NUMA0 = CPUs 0-31,64-95, NUMA1 = 32-63,96-127. `CR_CPU_MEMORY` + `task/cgroup,task/affinity`: o Slurm aloca **pares de hyperthreads de núcleos inteiros** (48 CPUs → 24 núcleos físicos; cpusets vistos: `0-23,64-87`, `32-55,96-119`). QoS 48a/48b: 48 CPUs e 48 GB por usuário. Ou seja, o job 876 (`-c 48`, 48 threads) rodou em **24 núcleos com 2 threads cada**, não em 48 núcleos: a razão TCPU/TELAPSE ≈ 46,7 conta hyperthreads.
- **Benchmark de layout (jobs 879/893, ~1 h de 24 núcleos):** crystalOMP 48 threads é o mais rápido no SCF (208 s) contra 229 s com 24 threads (HT dá ~10 %), 226 s no híbrido 24×2, 251 s com 24 ranks MPI, 264 s com 48 ranks; no SCF completo + 1 gradiente: OMP-48 667 s, híbrido 711 s, MPI-24 1094 s (gradiente máx. idêntico, 0,045424). Inputs e saídas em `~/work_crystal/bench_parallel/`.
- `Pcrystal`/`PcrystalOMP`/`Pproperties` estão linkados com OpenMPI (`libmpi.so.40`), que o módulo não carrega: usar `/home/hpc/software/openmpi/4.1.8-orca` (4.1.8, gfortran, com `plm/ras slurm`). Testado: MgO 4 ranks, energia idêntica à serial. OpenMPI 5 (`/usr/lib64/openmpi`, ohpc) não testado.
- OpenMP: `OMP_PLACES=threads` ou `cores` com 48 threads dão o mesmo binding efetivo (thread i → par `{i, i+64}` ou hyperthread individual) e o mesmo tempo.

## 2. Tempos medidos

| Sistema | Nível | Malha (IBZ) | Recursos | Tempo | Fonte |
|---|---|---|---|---|---|
| Ag2SeO3, 24 at., **P1**, 660 AO, 384 e⁻ | B3LYP, pob-TZVP-rev2 (Ag ECP), XXLGRID, TOLINTEG 8 8 8 8 16 | 3×3×3 (14) | 48 thr | SP: 1583 s, 13 ciclos SCF | job 876, 2026-11-17 |
| idem | idem, FULLOPTG | 3×3×3 | 48 thr | 2 pontos em 54 min (cancelado; ponto 1: grad. máx 0,038, RMS 0,010 vs limiares 0,00045/0,0003) | job 877 |
| MgO, 2 at., Fm-3m | PBE, POB-DZVP-REV2, XLGRID, TOLINTEG 7 7 7 7 14 | 2/4/6 (3/8/16) | 2 thr | SP ~4 s cada; FULLOPTG 4 pontos 23 s; PBE0 SP 20 s | teste skill, 2026-11-17 |
| TiO2 rutilo, 6 at. | PBE, POB-DZVP-REV2 | 3×3×4 | 4 thr | **P4₂/mnm** (16 op., 9 k) ATOMONLY 5 pontos 92 s × **P1** (1 op., 19 k) SP 136 s | teste skill, 2026-11-17 |

Ag2SeO3 B3LYP k333: E = −11683,685146661 Ha, gap indireto 3,9135 eV (última linha de gap do SCF). O riper (TURBOMOLE) dá gap 3,97 eV com outra base; energias totais entre códigos/bases/ECP **não** são comparáveis.

## 3. Armadilhas verificadas

1. **`run_watched` perdia o stdin** (2026-11-17, **corrigido no `global/job_watchdog.sh`**): o watchdog rodava `setsid "$@" &`; em bash não interativo, comando em background recebe `/dev/null` como stdin, e `run_watched crystalOMP < INPUT` terminava na hora com `ERROR **** INPUT **** END OF DATA IN INPUT DECK`. Agora é `setsid "$@" <&0 &` (testado: stdin chega, travamento ainda mata com rc 124). Valia para qualquer programa que lê do stdin.
2. **Rótulos de BAND** (2026-11-17): `ERROR **** BANDE **** UNKNOWN K-POINT SYMBOL` ao pedir `K` em FCC. Só os rótulos das Tabelas 14.1/14.2 existem → `--path-frac`.
3. **`DOSS.DAT`** (2026-11-17, MgO): cabeçalho `# NEPTS 6003 NPROJ 3 NSPIN 1`, eixo `E-EFERMI (HARTREE)` (já relativo a E_F), colunas = projeções na ordem do PROPS e **total por último** (soma conferida). NPT=6001 aceito (vira 6003 pontos).
4. **`fort.25`** BAND: cabeçalho `-%-0BAND   29   98 0.00000E+00 8.12012E-03-2.02766E-01` = IHFERM, NBAND, NKP, (DUM), DK, E_F em campos fixos (A3,I1,A4,2I5,3E12.5); números negativos colam (parsear por largura 12, nunca por espaço).
5. **Gap no SCF** é impresso a cada ciclo: usar a **última** ocorrência.
6. **Anisotropic SHRINK + simetria** (2026-11-17, TiO2 3×3×4 com 16 op.): roda com `NOSYMADA` (o manual p.125 diz que rede anisotrópica não é compatível com SABF).
7. **`fort.34` só existe se a otimização convergiu**; no meio do caminho, usar `optcNNN`/`optaNNN` (renomear para `fort.34`, keyword EXTERNAL).
8. **POSCAR → P1** perde simetria: TiO2 gastou 19 k na IBZ em vez de 9 e mais integrais. Sempre preferir `crygeo` com grupo espacial.
9. `sacct COMPLETED`/rc 0 não provam nada: o `properties` saiu com rc 0 mesmo com `ERROR **** BANDE ****` (2026-11-17). Validar por `EEEEEEEEEE TERMINATION` + `SCF ENDED - CONVERGENCE` (+ `OPT END - CONVERGED`).
10. O CRYSTAL **sobrescreve** a saída (o job redireciona para `crystal.out`): o `job_crystal.sh` renomeia o anterior para `crystal.out.<data>` antes de rodar.

## 4. Do manual (não testado aqui; conferir antes de depender)

- Default de otimização no CRYSTAL23 = FULLOPTG (até o CRYSTAL09 era só átomos); `FINALRUN 4` default (p.195, p.207).
- Optimização com SMEAR: gradiente analítico incompleto; com smearing ~0,001 Ha ainda serve (p.188).
- RSH (HSE06, HSEsol, LC-ωPBE...): sem expansão bipolar na troca, integrais em modo direto, custo 2–3× (p.138).
- Rede de Gilat: ISP efetivo = IS·NINT(MAX(ISP,IS)/IS) (p.125). O manual (p.126) diz que o código aceita 413 k na rede de Monkhorst e 2920 na de Gilat (frase possivelmente antiga); conferir se usar malhas muito densas.
- NEWK com IS menor que o do SCF → imprecisão na Fourier F_g → F_k (p.346).
- HF/híbrido: autovalores HF não aproximam bem excitações ópticas (p.309-310).

## 5. Bandas (2026-11-17)

- **Gap no caminho ≠ gap da rede SCF.** Ag2SeO3 B3LYP k333: rede 3,9135 eV, caminho Setyawan–Curtarolo 3,845 eV (VBM em M1–A, fora da malha 3×3×3). A banda de valência passa 0,07 eV acima do E_F impresso (que vem da rede SCF). Um parser que decide "ocupada se max(E) ≤ E_F" erra (deu gap −0,52 eV na 1ª versão); o certo é "banda de condução = primeira inteiramente acima de E_F".
- `fort.25` com ISS grande imprime as coordenadas do segmento em I5 (não 6I3): pular o 3º registro por linha, não por largura.
- ISS = 1800 é aceito pelo `properties` (pontos irracionais do monoclínico aproximados com erro 5×10⁻⁵).

## Origem (IFSO) em grupos com dois settings — verificado 2026-11-18 (TiO2 anatase, I4₁/amd 141)
- Sintoma: `TESTGEOM` com `IFSO=0` (default = **2º setting** da ITA, manual p.19 nota 8) dá "CENTRING CODE 6/0", 12 átomos na célula primitiva de 68,78 Å³ e densidade 7,715 g/cm³ (2×; Ti–Ti 1,89 Å). Verify em volume/contagem falha com `MISMATCH`.
- Causa: as posições padronizadas do spglib estão no **1º setting**; sem IFSO o CRYSTAL as lê no 2º.
- Correção: `IFSO=1` no cabeçalho (`0 0 1`). Resultado: 6 átomos na primitiva, 3,857 g/cm³, distâncias idênticas ao POSCAR (Δ 1e-9 Å). Aplicado no `cry_symm.py` (`TWO_ORIGIN_SETTINGS`, parâmetro `ifso`); o `--verify` deve dar `OK` antes de qualquer job.
- Diagnóstico barato: célula P1 da primitiva (6 átomos) e convencional (12) devem dar 3,857 g/cm³; se der outro valor, o problema é o grupo/origem.

## SHRINK em rede de corpo centrado (I) — verificado 2026-11-23 (TiO2 anatase, I4₁/amd)
- A primitiva do CRYSTAL para a rede I tem a1=(-a/2,a/2,c/2), a2=(a/2,-a/2,c/2), a3=(a/2,a/2,-c/2): a C4 leva a1→-a3, então **IS1 = IS2 = IS3 é obrigatório**, mesmo com |b3| ≠ |b1| (0,374 × 0,284 Å⁻¹). Malha anisotrópica (3 3 2 da célula convencional, ou 3 3 4 da regra Auto na primitiva) → `ANISOTROPIC SHRINKING FACTOR NOT COMPATIBLE WITH SYMMETRY: DIRECTION 3 AND DIRECTION 1 MUST BE EQUAL` + `ERROR **** CAPPA **** SHRINK BREAKS SYMMETRY` em 0,05 s (job 901, 9 malhas). `NOSYMADA` não resolve.
- Correção: malha isotrópica N×N×N com N = max_i int(l·|b_i|+0,5) (nunca menos densa que o Auto do VASP); 4×4×4 → 13 k na IBZ, TESTPDIM OK.
- Teste rápido de SHRINK no login: `TESTPDIM` no bloco SCF (segundos). O `crystalOMP` fora do job precisa de `LD_LIBRARY_PATH=/opt/intel/oneapi/compiler/2026.2/lib` (libiomp5.so).

## Slabs com SLABCUT — verificado 2026-11-23 (TiO2 anatase HSE06, `cry_slab.py`)
- Índices de Miller do `SLABCUT`/`SLABINFO` = célula **convencional** também na rede I tetragonal (área (101) 19,346 Å², (001) = a² 14,203 Å², (110) = a√2·c/2 25,45 Å² porque o vetor de centragem (½,−½,½) fica no plano).
- `SLABINFO` + `TESTGEOM` lista as camadas de um período (z decrescente; camada 1 = topo); o `SLABCUT` corta NL camadas a partir de ISUP descendo. Cada `TESTGEOM` leva ~0,05 s: 7 planos × todos os cortes estequiométricos até 20 Å = 20 s no login.
- Simetria entre faces lida da lista `SYMMOPS` do slab gerado: existe operação com R33 = −1 (inversão, espelho no plano, C2 no plano). Ex. (101) ISUP 1 NL 18: 2 ops, ambas z→+z → assimétrico (O em cima, Ti embaixo), embora estequiométrico.
- Ligações quebradas/Å² por face (Ti–O < 2,3 Å, CN bulk 6) são coerentes com a ordem de γ de Lazzeri 2001 (sem o (112); 2026-12-02: nos γ HSE06 relaxados (001) ≳ (110), então é só triagem): (101) 0,0517 < (100) 0,0556 < (112) 0,0686 < (001) 0,0704 ≈ (103) 0,0717 < (110) 0,0786.
- (111) da anatase: camadas a ~0,2 Å e área 52,8 Å²; o corte mais fino (NL 3, 3 átomos) aparece como "terminação" própria — artefato de monocamada, ignorar.

## DOSS com base all-electron — verificado 2026-11-23 (TiO2, pob-TZVP-rev2 interna, Ti sem ECP)
- `cry_props.py` com o default `--bands-below 40` e HOMO 38 começou a janela na banda 1 (Ti 1s, ~−180 Ha): `DOSS.DAT` com passo de 818 meV, inútil. Com `--bands-below 16` (janela 22–78: Ti 3p até a condução) o passo cai para 13 meV (−35 a +43 eV). O script agora avisa quando a janela começa na banda 1. Ag2SeO3 (Ag com ECP) não foi afetado (janela 152–232).

## FINALRUN que diverge depois da otimização convergida — verificado 2026-11-24 (TiO2 (001) slab NL 18, HSE06, ATOMONLY)
- A otimização imprimiu `CONVERGENCE TESTS SATISFIED AFTER 5 ...`, mas o ponto seguinte (FINALRUN 4: reclassificação das integrais na geometria final) teve SCF divergente (DIIS test ~5e3 por 188 ciclos, `NaN`, `forrtl severe (174) SIGSEGV`). `fort.9` ficou com 0 B: o RESTART padrão não serve.
- Não confundir: em run `EXTERNAL`, o `fort.34` da pasta é a geometria de ENTRADA (bulk) até a otimização convergir; ter um `fort.34` não prova convergência.
- (2026-12-11) Também em metal 2×2 (Nb4C3 hcp, PBE-D3, 24 CPU): `CONVERGENCE TESTS SATISFIED AFTER 20 ...` e o ponto 21 (FINALRUN) deu `NaN` no ciclo 0 + SIGSEGV. A geometria convergida está no `crystal.out` (bloco do ponto 21: célula e coordenadas); o `fort.34` da pasta continua sendo a ENTRADA em run `EXTERNAL` (conferir `a` contra o de entrada). Reconstruir o `fort.34` copiando o de entrada e trocando célula e coordenadas, e validar com TESTGEOM (mesmo nº de operações).
- (2026-12-12, Bohr, Nb4C3 2×2, PcrystalOMP) Mesmo padrão em 3 classes: 4 critérios `CONVERGED YES`, ponto seguinte `NaN` + SIGSEGV/Bus error. Driver idempotente não pode reenviar com `RESTART` (cai no mesmo ponto): detectar geometria convergida, pular e fazer SP novo na última `optc*`.
- Recuperação barata sem trocar parâmetros: mesmo INPUT + `KEEPSYMM` + `ATOMDISP` (antes de `OPTGEOM`) com Δ = coord. do último ponto convergido − coord. inicial dos átomos da unidade assimétrica (Å; ler os dois blocos do `crystal.out`). Conferir com `TESTGEOM` (geometria e nº de SYMMOPS) antes de submeter. Um ATOMONLY partindo dali refaz a classificação e o SCF começa do zero (guess atômico).
- (2026-11-27) `job_crystal.sh` não tem `--mail-user/--mail-type` no cabeçalho (regra do cofre: `ALL` em todo job): passar no `sbatch`; a ressubmissão interna (`resubmit()`) não repassa e-mail.
- (2026-11-27) Liga SQS 54 át. (Ti/Zr/Nb/Fe/Al/Mn, P1, POB-TZVP-REV2 interna, k 3³): 1987 AO, 905 e⁻, 14 k IBZ; a base interna cobre Zr/Nb (5º período, Laun & Bredow 2022). Metal: `SMEAR 0.001` mantém gradiente analítico (manual p.127).

## SCF de metal (liga SQS 54 át.) — verificado 2026-11-29 (tizrnbfemnal, PBE, k 3³, harpia)
- `FMIXING 30` + DIIS padrão (Γ-only) + `SMEAR 0.001` não convergiu em 930 ciclos (DETOT 0,1–1,8 Ha oscilando, cargas atômicas espalhadas = charge sloshing). `FMIXING 80` + `BROYDEN 0.0001 50 2` (exemplo de metal do manual, p.100) + `SMEAR 0.01` convergiu em 200 ciclos (estável no ~50). O Broyden ligado no ciclo 2 com guess atômico dá um salto de +3000 Ha no ciclo 3 que se recupera; se divergir, ISTART 6–8. Não usar LEVSHIFT com Broyden (manual). Alternativa não testada: `SLOSHING` (DIIS sobre todos os k com pesos de Kerker).
- `SMEAR 0.01` em 54 át.: F−E = −0,35 Ha (0,18 eV/át.); o gradiente analítico é dF e só é completo a ~0,001 (p.127/196). Energia: E₀=(E+F)/2.
- `job_crystal.sh`: walltime no meio do SCF → `fort.9` 0 B → a ressubmissão recomeça o SCF do zero (583 ciclos perdidos). Em SCF longo pedir walltime que caiba o SCF inteiro.

## MXenes / fases MAX (verificado 2026-12-01, harpia, CRYSTAL 23.1.0.1)
- D3: keyword isolada `PBE-D3` (também `HSE06-D3`, `PBE0-D3`; D3(BJ) com parâmetros automáticos). `PBEXC-D3` → `RDDFTP KEYWORD NOT RECOGNIZED`. `cry_input.py --disp d3` escreve a forma certa.
- POB-TZVP-REV2 interna cobre Nb (ECP, 13 e⁻), V, Al, C, O, F, H.
- M4AlC3 (P6₃/mmc) → monocamada M4C3: `SLABCUT` `0 0 1` / `5 7` (ISUP 5, 7 camadas) dá M C M C M C M sem Al, 12 operações; sítios na face de cima: top (0,0), hcp (1/3,2/3), fcc (2/3,1/3).
- `ATOMSPIN` usa a numeração da célula do CRYSTAL (conferir com TESTGEOM): no crygeo do `cry_symm.py` para V4AlC3 os Al vêm primeiro (V = 3–10).
- Nb4AlC3, 16 át., k 12×12×2 (38 k IBZ, Gilat 24), 432 AO, 48 threads, SMEAR 0,001: PBE-D3 converge sem Broyden (26 ciclos, 107 s; Broyden 24 ciclos); HSE06-D3 + Broyden: 22 ciclos, 446 s (~19 s/ciclo) + GRADCAL 103 s (job 1137). Metal pequeno e bem comportado: muito mais barato que a liga SQS de 54 át. (920 s/ciclo HSE06).
- `GRADCAL` (bloco 3) mede o gradiente atômico num SP sem abrir OPTGEOM (evita o restart automático do `job_crystal.sh`).
- crygeo do `cry_symm.py` não tem linha de título: INPUT montado à mão precisa do título antes de `CRYSTAL` (senão `CHOOSE: MOLECULE/POLYMER/SLAB/CRYSTAL`).

- 2026-12-01 — `cry_input.py --broyden` recebe a linha inteira do BROYDEN (3 valores: `--broyden "0.0001 50 2"`, com `--fmixing 80`); `--broyden 80` gera `BROYDEN / 80` e o CRYSTAL aborta em 0,04 s com `ERROR **** scf input **** FORMAT ERROR IN INPUT DECK` (job sai COMPLETED, 6 min por lote). Sempre testar a sintaxe de um INPUT novo (crystalOMP 30 s, `LD_LIBRARY_PATH` com `/opt/intel/oneapi/compiler/2026.2/lib`) antes de submeter lote.

## OPTGEOM em metal com BROYDEN: SCF falso a partir do 2º ponto — visto 2026-12-03 (Nb4AlC3/V4AlC3, 16 át., harpia)
- FULLOPTG com `FMIXING 80` + `BROYDEN 0.0001 50 2` + `SMEAR 0.001`: ponto 1 normal; depois E salta (HSE06: −1168 → −88797 Ha, gradientes `*****`, e o SCF ainda imprime `CONVERGENCE`), ou `MIXFG3 TOO MANY ITERATIONS`, ou NaN/SIGSEGV. 1 de 14 otimizações (12 PBE-D3 + 2 HSE06-D3) convergiu. Causa NÃO testada (suspeita: Broyden + densidade do passo anterior).
- Piloto SP com BROYDEN passar não valida a receita para OPTGEOM. Conferir E e volume ponto a ponto; `SCF ENDED - CONVERGENCE` sozinho não basta.

## OPTGEOM em metal: BROYDEN + NOGUESS (2026-12-08, V4AlC3 PBE-D3, 8×8×1)
- `FMIXING 30` + `BROYDEN 0.0001 50 2` + `NOGUESS` no bloco OPTGEOM: `OPT END - CONVERGED` em 12 pontos. A mesma malha sem BROYDEN oscilou no SCF do ponto 1. Não testado em híbrido.
- `job_crystal.sh` não traz `--mail-user/--mail-type`; a regra de e-mail exige uma cópia com essas linhas no cabeçalho (opções só na linha do `sbatch` se perdem na ressubmissão).

## Autovalores e populações a partir do `fort.9` (2026-12-08, Ag2SeO3 B3LYP, CRYSTAL 23.1.0.1)
- `SETPRINT 66 -N` no SCF imprimiu só até a banda ocupada+4 (196 de 660): não fecha a contagem de elétrons com SMEAR alto.
- Todas as bandas nos k do SCF: `BAND` no `properties` com uma linha por fila da malha (NSUB = nº de pontos da fila; 4 pontos × 660 bandas em 0,4 s). Uma execução por fila.
- `fort.25` traz autovalores absolutos (Ha), por ponto k; `BAND.DAT` traz E − E_F.
- `PPAN` no `properties` (<1 s) dá Mulliken por camada da densidade com SMEAR.
- SMEAR num isolante com kT ≪ gap: a `EFERMI` impressa não é única (diferiu 1,4 eV do μ de neutralidade em kT = 0,1 eV); para σ ≥ 0,5 eV difere <1 meV.

## SP com walltime curto no `job_crystal.sh` recomeça do zero (2026-12-09, V4AlC3 HSE06-D3, job 1277 -> 1278)
- `-t 02:00:00`: o job corta o CRYSTAL 20 min antes do fim e se ressubmete; `sacct` mostra COMPLETED sem o SCF ter convergido.
- A ressubmissao nao repassa `-t` nem `-J` (volta aos valores do cabecalho: 3 dias, `cry`).
- SP interrompido no SCF deixou `fort.9` vazio e o INPUT nao tinha `GUESSP`: o novo job repetiu os mesmos ciclos (1h39 perdidas).
- SP hibrido: pedir walltime com folga (o padrao de 3 dias serve).

## Monocamada 2D metálica Nb4C3 e V4C3 (2026-12-10, CRYSTAL 23.1.0.1)
- Nb4C3 HSE06-D3 SP 11×11×1: com `BROYDEN 0.0001 50 2` o SCF oscilou (40 ciclos, saltos de dezenas de Ha); sem BROYDEN, `FMIXING 30` + `GUESSP` do `fort.9` PBE: 11 ciclos.
- Teste FM: não usar `GUESSP` de uma solução que colapsou para NM (apaga o `ATOMSPIN`).
- Bandas 2D hexagonal: `KPATH_CRYSTAL` Γ-M-K-Γ escrito à mão (ISS 6: `0 0 0 0 -3 0`, `0 -3 0 -2 -2 0`, `-2 -2 0 0 0 0`); `cry_props.py` precisa de `--newk N N 1` (o default multiplica o 3º eixo por 3).
- Metal com poucos k: E_F do SCF e do NEWK diferiram 0,096 eV; `bands.csv` usa o do SCF e a DOS o do NEWK: alinhar antes de plotar lado a lado.
- `cry_parse.py kconv` quebra (TypeError) se alguma malha não terminou (corrigir no script).
- V4C3 2D, 4×4×1, FULLOPTG com BROYDEN+NOGUESS: SIGSEGV no ponto 2 (causa não identificada).

## Colapso de OPTGEOM, frequências em fragmento e jobs curtos (2026-12-10, Nb4C3Tx/V4C3, CRYSTAL 23.1.0.1)
- FULLOPTG 2D (`o_top`): trust radius cresceu até o teto padrão 4,0; no ponto 12 a `PREDICTED ENERGY CHANGE` foi −3,84 Ha e `MAX DISPLAC.` 3,49 (corridas sãs do estudo: ≤ 0,05 e ≤ 0,27); ponto seguinte E −492 → −6942 Ha com `SCF ENDED - CONVERGENCE`, depois `WBECKE_F NEIGHBOR LIST TOO BIG`. Refeito da última geometria sã com `MAXTRADIUS 0.5` (bloco OPTGEOM): convergiu em 9 pontos. Visto uma vez.
- Antes de refazer: tirar `OPTINFO.DAT`/`HESSOPT.DAT`/`fort.9` da pasta (o job acrescenta `RESTART` sozinho).
- No mesmo `o_top`, o ponto 2 teve `SCF ENDED - TOO MANY CYCLES` (1500, ~2,4 h) e o optimizer seguiu.
- `FREQCALC` + `FRAGMENT` remove a simetria: `GUESSP` de um `fort.9` simétrico aborta com `ERROR **** READFG **** RESTART NOT POSSIBLE - SYMMETRY INCOMPATIBILITY`.
- Base all-electron (V): a janela padrão do `cry_props.py` pegou caroço (DOS com passo 90 meV); `--bands-below 15` (a partir da 1ª banda de valência) → 8 meV.
- `job_crystal.sh` em partição de 30 min: margem de ressubmissão (90 min) e corte de 20 min antes do fim não cabem; usar `--export=ALL,RESUBMIT_MARGIN_MIN=5` e só para cálculos de poucos minutos.

## Retomada de SP e reenvio no `job_crystal.sh` (2026-12-10, teste real jobs 1305–1312, Nb4C3 HSE06)
- `fort.79` só é gravado com `SAVEWF` no INPUT (o script acrescenta em SP). Retomada: `fort.79` → `fort.20` + `GUESSP`.
- Retomar de SCF longe da convergência (último |DETOT| 1,7 Ha) divergiu (até +282 Ha): o script só salva com |DETOT| < 0,1.
- Cadeia de 3 jobs de 15 min convergiu com a mesma energia do SP contínuo (diferença 6e-8 Ha).
- Reenvio agora preserva `-J`, `-t`, `-o`, `-e`; margem = min(90, walltime/4); corte = min(20, walltime/6).

## harpia: par16/par8 e SCF divergente (2026-12-10)
- O limite das QoS `harpia_16`/`harpia_8` é `GrpTRES cpu=16`/`cpu=8`: vale para a **partição inteira, somando todos os usuários**. Cancelar um job para reenviar pode perder a vaga (job de outro usuário entrou 2 s depois). Antes de `scancel` + `sbatch`, olhar `squeue -p par16 -a`.
- Metal 2D com SMEAR, `FMIXING 30`, 1º SCF de FREQCALC (Nb4C3H2): oscilou ~27 Ha acima por 142 ciclos, com o mesmo input que convergiu para O/F/OH. Com `BROYDEN 0.0001 50 2` a energia chegou ao valor correto em ~30 ciclos. Vigiar os primeiros ~50 ciclos de qualquer SCF novo.

## FREQCALC com BROYDEN (2026-12-10, Nb4C3 + H, PBE-D3, job 1313)
- `BROYDEN 0.0001 50 2` convergiu o SCF central, mas o SCF de um ponto deslocado divergiu desde o ciclo 2 até `NaN` + SIGSEGV (causa provável, não isolada).
- `job_crystal.sh` não copia `FREQINFO.DAT` do scratch: não há `RESTART` de FREQCALC depois de uma falha.
- Reenvio (job 1315) sem `BROYDEN` e com `GUESSP` do `fort.9` da corrida falhada: SCF central 10 ciclos, deslocamentos 10–11, terminou. As duas mudanças foram juntas: a causa segue não isolada.

## `fort.34` escrito à mão e CONFCNT em 2D (2026-12-10)
- Matrizes de simetria cartesianas no `fort.34`: gravar as linhas de R (r' = R r + v). Com a transposta, eixos de ordem 3 dão `ERROR **** MULTIP **** SYMMOPS DO NOT FORM A GROUP` (operações de ordem 2 não acusam).
- `SCELCONF` + `CONFCNT` funciona em monocamada 2D (`EXTERNAL`); o rótulo é o do átomo na célula primitiva.
- `GRADCAL` vai no bloco SCF; no bloco de geometria: `KEYWORD GRADCAL NOT ALLOWED`.

## OPTGEOM de metal 2×2: ponto 2 diverge (2026-12-10, Nb4C3 + O/F, PBE-D3, job 1317)
- `FMIXING 30` + DIIS + `SMEAR 0.001`: ponto 1 convergiu do chute atômico (48 ciclos); ponto 2, partindo da densidade anterior, saltou para +2879 Ha no ciclo 2 e não voltou. `NOGUESS` proposto, ainda não testado nesse caso.
- 920 AO, 6 operações: SCF + gradiente do ponto 1 = 579 s em 48 CPUs.

## `cry_kpath.py`/`cry_props.py` em lâmina 2D (2026-12-10)
- Tratam como 3D (caminho Γ–M–K–Γ–A–L–H…, NEWK 33×33×3). Em 2D: ficar só com os 3 primeiros segmentos do `KPATH_CRYSTAL` e passar `--newk 33 33 1`.

## 2026-12-10 — slabs metálicos (Mxenes Nb/V, PBE-D3 e HSE06-D3)
- `BROYDEN 0.0001 50 2` + `FMIXING 80` convergiu V4C3 FM HSE06-D3 (49 ciclos, onde só FMIXING 80 oscilou); o BROYDEN com os mesmos parâmetros precedeu divergência num SCF de FREQCALC (Nb4C3H2).
- Supercélula 2×2 metálica (`FMIXING 30`): o SCF salta centenas a milhares de Ha no ciclo 2 e pode voltar só em 30–72 ciclos. Guard por energia (E(ciclo 1)+50 Ha no ciclo 30) é apertado demais: SCFs que convergiram estavam nesse limite.
- 2026-12-11 (mesma 2×2): `SLOSHING`, `THREDIIS 0.1` e `FMIXING 80`+`BROYDEN` não salvaram um SCF que o padrão não convergia (0/3). `SMEAR 0.01` → `GUESSP` a 0.001 convergiu (37 + 31 ciclos). Antes de reenviar uma OPTGEOM, diff do INPUT contra as tentativas que já falharam.

## Bohr (PBS), build própria (2026-12-11)
- `source ~/software/crystal_env.sh`; job: `~/software/crystal_job.pbs` (`par40`, `LAYOUT=omp|mpi|hybrid`); rebuild: `~/software/build_crystal.sh`. O `job_crystal.sh` da skill é Slurm/harpia: não serve aqui.
- Os `.o` do `Pdistrib` trazem constantes do OpenMPI embutidas: linkar com OpenMPI (3.1.4 do OHPC, com openib + tm), nunca Intel MPI. O `Makefile` usa `PLIB` vazio: passar ScaLAPACK/BLACS/MPI nele.
- MgO HSE06 k666, 4 núcleos (nó de login): serial 170 s, OMP 46 s, MPI 53 s, híbrido 2×2 51 s; energias iguais. Layout em 40 núcleos ainda não medido.
- (2026-12-11) `job_crystal_bohr.pbs` (PBS; `qsub -v DIRS="a b",PACK=N`): corte por walltime, `.cut` e `RESTART` de OPTGEOM testados (MgO, fila `teste`). **`qsub` de dentro do nó chega ao servidor, mas a fila `teste` recusa por limite por usuário** (`would exceed queue generic's per-user limit`): auto-reenvio não validado na `par40`; se falhar, o job sai com código 3 e imprime o `qsub` manual.
- (2026-12-11) bash 4.2 do CentOS 7: `set -u` + array vazio (`"${A[@]}"`) dá erro; não usar `set -u` em job.sh. Reenvio só de pasta cortada por walltime (marcador `.cut`): reenviar pasta com FAIL real vira laço infinito.
- (2026-12-11) Biblioteca de bases do CRYSTAL: páginas estáticas `https://www.crystal.unito.it/Basis_Sets/<elemento-em-inglês>.html` (texto puro, ex. `silver.html`); o site novo (`basis-sets.php`) dá 404. Ag com ECP 28 = Z 247; sem ECP = Z 47. Bases TURBOMOLE (`~/software/TURBOMOLE/basen`) viram CRYSTAL com `scripts/tm2cry_basis.py` (def2-TZVP, poda de primitivas < 0,1; Ag mantém o ECP da pob).
- (2026-12-11) INTRAMAN (Raman por CPKS) exige INTENS e INTCPHF no FREQCALC e funcional da lista CPKS (B3LYP ok; manual L7493–7506, L11756–11776); `TENSONLY` para depois dos tensores (L11860).

## SCF que estoura 200 ciclos dentro de OPTGEOM não é terminal; THREDIIS piora (2026-12-11, Nb4C3 2×2, PBE-D3)
- `SCF ENDED - TOO MANY CYCLES` no meio de uma OPTGEOM é seguido de `INFORMATION **** OPTGEOM **** RESTART SCF WITH ATOMIC P`: o CRYSTAL refaz o ponto do chute atômico (fcc_oh0_01, ponto 3: 200 ciclos perdidos, refeito e convergido em 57). Não cancelar por isso; cancelar só se o refeito também falhar.
- Salto no ciclo 2 de cada ponto (E −2043,7 → −240 Ha) com `GUESSP`/densidade do ponto anterior, FMIXING 30 + DIIS padrão: SP isolado no geometria do ponto 2 com a densidade do ponto 1 (`fort.79`, `GUESSP`) reproduz o salto (−241,9 contra −240,0 Ha) e serve de banco de teste. `THREDIIS 0.001` (DIIS adiado, mistura linear) divergiu para +23725 Ha; o padrão chegou a −2043,75 Ha em 60 ciclos.
- A rampa SMEAR 0.01 (atômico) → 0.001 (`GUESSP`) → OPTGEOM com `GUESSP`, passo 0.1, converge hcp em 2×2 (20 pontos, 15–70 ciclos/ponto); no fcc há saltos grandes por ponto (14–88 ciclos, um ponto refeito).

## Job multi-pasta e ATOMSPIN (2026-12-12, MXenes, jobs 1327/1342)
- `WORK=…/$JOBID/$(basename "$DIR")`: pastas homônimas (`classeA/c_opt`, `classeB/c_opt`) partilham o scratch; a segunda acha o `OPTINFO.DAT` da primeira, entra com `RESTART` na geometria errada (`GROTA1 ALL G-VECTORS USED`) e ainda copia `OPTINFO/HESSOPT` para a própria pasta. Usar nome único por caminho e `rm -rf` antes.
- `ATOMSPIN` aceita só +1, -1, 0 (`ERROR ATOSPI`): é sinal, não magnitude.
- AFM que quebra a simetria (`ERROR ATOSPI SPIN SETTING NOT COMPATIBLE WITH SYMMETRY`, job 1343): `ATOMSPIN` não reduz a simetria (manual L5360–5365). No bloco de geometria, antes de `BASISSET`: `MODISYMM` / `N` / `átomo flag …` (flag 1 = spin up, 2 = down). Testado com `TESTPDIM` (12-12): 12→6 operações (AFM-A/B), 8→4 (stripe); sem ele o mesmo teste dá o erro.

- **(2026-12-12) SCF colapsado passa nos testes de texto:** SPIN+BROYDEN (MXene V4C3, PBE-D3) deu `SCF ENDED - CONVERGENCE` + `TERMINATION` com E 162–317 Ha abaixo do NM (jobs 1343). Conferir E contra um caso de referência (>1 Ha = lixo); o `is_done` do `job_crystal.sh` pula esses diretórios.
- **(2026-12-12, movido da nota dos MXenes) COHP do CRYSTAL:** com todos os AOs do átomo dá Nb–C antiligante (semicore, base não ortogonal): restringir a camadas de valência (Nb d × p/s do vizinho). COOP total confere com PPAN. Dados: `nb4c3tx/dos-ligacao{,-dp}_*`, scripts `nb4c3tx/_analise/{make_props_bonding,make_props_dp,bonding_lib}.py`.

## Convergência de k por SP em sistema magnético (2026-12-14, liga TiZrNbFeMnAl)
- `GUESSP` aceita densidade de cálculo com outra malha k ou geometria: exige mesma simetria, átomos, funções de base e camadas, na mesma ordem (manual L6244–6255; o programa não confere).
- Em paisagem magnética plana, SPs partindo do chute atômico (`ATOMSPIN`) podem cair em estados diferentes a cada malha, e o ΔE deixa de medir só k. Semear todas com o `fort.9` convergido de uma delas (`GUESSP`, sem `ATOMSPIN`) e conferir os momentos antes de usar o ΔE.

## Divergência na troca de geometria de referência (OPTGEOM, metal 2×2) — verificado 2026-12-14 (Bohr, Nb4C3/V4C3, PBE-D3)
- Diagnóstico: após `***** NEW REFERENCE GEOMETRY *****`, a linha `NUMBER OF COUPLE SETS (NEW, OLD, FOUND)` com FOUND bem menor que NEW (12–22 % a menos) antecede SCF divergente (densidade anterior projetada na nova classificação). Não acontece só no FINALRUN.
- **`OPT END - CONVERGED` pode ser falso:** `mix_oh3_32` teve 2 SCF `TOO MANY CYCLES` (E = +4561 e −1929 Ha) depois da reclassificação e ainda imprimiu `OPT END` com a energia antiga. Validar também o último SCF antes do `OPT END`.
- Correção candidata, NÃO testada: `NOGUESS` no bloco OPTGEOM (manual §7.2.5, p.189).
- (2026-12-16, Bohr, job 367601) Restart de OPTGEOM com `OPTINFO.DAT` de raio de confiança colapsado (~1e-5) aborta com `MPI_ABORT` na rank 7 logo após `TOTGRA`; a causa só está em `fort.87` (`ERROR **** BFGS_ **** PXK TOO SMALL`), não no `crystal.out`. Os `forrtl SIGTERM` são o OpenMPI matando os outros ranks (não é morte externa): ler sempre `fort.87`. Passos rejeitados com raio 2,5e-4…1,6e-5 deram ΔE ≈ +1,9e-4 Ha constante (esperado ~1e-7): energia descontínua na geometria; restart simples não resolve. Copiar também `HESSOPT.DAT` no restart.
- (2026-12-15) `NOGUESS` custa ~100 ciclos SCF/ponto (T2 `mix_oh2_05`: 180/38/129/110/51/91/58) contra ~25 com `GUESSP` (classes 2×2 que convergiram): ~1 h/ponto em 40 núcleos. Usar só como recuperação depois da queda, não no INPUT de partida. Classe com 4 critérios `CONVERGED YES` e queda no ponto seguinte: não relançar OPTGEOM; SP+`GRADCAL` na última `optc` (grad < 4,5e-4 confirma).

- (2026-12-17, bohr) **Órfão após kill de walltime do PBS:** `run_watched` roda o programa com `setsid`; o crystalOMP do job 367615 (morto por walltime) seguiu vivo e colidiu com o 367638 reiniciado na mesma pasta (crystal.out com buraco de NULs e linhas idênticas ao job anterior, `forrtl severe (256) unit 85 ... /dev/null`, `io error`). Antes de resubmeter na mesma pasta: conferir que não há crystalOMP vivo do job anterior e mover fort.*/diis_*/crystal.out para subpasta. **Corrigido 2026-12-17** no `global/job_watchdog.sh`: mesma sessão do job (sem `setsid`), trap de TERM/INT/HUP e PDEATHSIG. Provado na fila `teste` com kill de walltime real (367651): a versão antiga seguiu escrevendo, a nova morreu no kill. `gate.py` agora recusa `setsid`/`nohup`/cópia local do watchdog (ORFAO).
- (2026-12-17) `job_crystal_bohr.pbs`: traz `#PBS -M/-m abe` e não se reenvia mais sozinho; no fim do walltime grava `RESUBMIT_PENDING` e o reenvio é por `orq submit` (`AUTORESUB=1` volta ao antigo).
- (2026-12-17, bohr 367652, MgO PBE SMEAR 0,01) `NUMGRATO` custa 2N+1 SCFs (N sem as translações) e, com SMEAR, deriva **E0 = (E+F)/2**, não F: a força de Mermin é −dF/dR, refazer a diferença finita com `FREE ENERGY (F)` de cada SCF. Com `MAXCYCLE 1` sai 1 ponto completo e termina em `OPT END - FAILED`/`GEOMETRY OPTIMIZATION FAILED`; validar por `SYMMETRY ALLOWED FORCES (NUMERICAL)`.

- **2026-12-19:** ao mover resíduo de job com `EXTERNAL`, deixar (ou copiar de volta) o `fort.34` no dir principal; senão `EXTRN GEOMETRY DATA FILE NOT FOUND` (bohr 367678).

- **(2026-12-20, bohr 367695) INPUT escrito à mão com `RESTART` sem `OPTINFO.DAT`** aborta em 5 s (`RESTART FILE OPTINFO.DAT NOT FOUND`). Para otimização nova partindo da densidade anterior: `EXTERNAL` (fort.34) + `GUESSP` no bloco SCF (fort.20), sem `RESTART`. `RESTART` só retoma o otimizador (`OPTINFO.DAT`).

- **(2026-12-23, bohr 367746) `GUESSP` em OPTGEOM nova só com densidade da mesma geometria:** densidade da geometria inicial usada em `EXTERNAL` de um `optcNNN` distante deu `COUPLE SETS` 17501/17367/15226 (13% não encontrados), CYC 0 ~10 Ha abaixo do físico e SCF divergente (+2e4 Ha). Conferir FOUND = NEW e CYC 0; senão, gerar a densidade na própria geometria (SP SMEAR 0.01 atômico → SP 0.001 `GUESSP` → OPTGEOM); correção em teste, bohr 367752.

- **(2026-12-23, bohr 367749) `PXK TOO SMALL` de novo (ver job 367601 acima):** 9 h de 72 h, não era walltime. Sinais antes do abort: MAX GRADIENT constante por vários pontos, deslocamento → 0, energia alternando entre duas soluções SCF (~0,5 mHa). Conferir `fort.87` antes de culpar walltime. Correção em teste (367757): OPTGEOM nova (sem `RESTART`) da `optc` de menor energia, rampa SMEAR 0.01→0.001 na própria geometria, `TOLDEE 10`.
- **(2026-12-23, bohr 367757) SCF vaivém + `TOLDEE 10`:** Nb4C3 2×2 PBE-D3, SMEAR 0.001: SCF alternou entre duas soluções (0,45 mHa) por ~400 ciclos sem atingir 1e-10 e divergiu no ciclo 538 (histórico DIIS de 376; causa da explosão é hipótese). Reenvio com `TOLDEE 8` + `HISTDIIS 20` (367758), resultado ainda não conhecido.
- **(2026-12-23, bohr 367758) `HISTDIIS 20` explodiu o SCF no CYC 22** (−2009,8 → +12200 Ha; Nb4C3 2×2 PBE-D3, SMEAR 0.001, FMIXING 30), enquanto a mesma trajetória com histórico padrão (367757, idêntica até o CYC 21) seguiu até ~−2044,92. Não encurtar o histórico DIIS nesse tipo de sistema. No mesmo caso, reiniciar (`GUESSP`) da densidade SMEAR 0.001 convergida deu salto de +365 Ha no CYC 2; partindo da densidade SMEAR 0.01 convergiu em 33 ciclos. Correção em teste: bohr 367761.
- (2026-12-25, bohr 367790) Diretório novo com `GUESSP`: o CRYSTAL lê `fort.20`; copiar só o `fort.9` aborta na partida (`COPY OF WAVEFUNCTION FILE fort.20 CAN NOT BE FOUND`, `MPI_ABORT`). Antes do submit: `cp <origem>/fort.9 <dir>/fort.20` e `cmp`.

## Driver de lote 2×2 na Bohr (2026-12-28, jobs 367806/367808)
- **Laço de `FINALRUN`:** `CONVERGENCE TESTS SATISFIED` 62× em `fcc_oh1_04` (a cada reclassificação o 1º ponto passa 0,0028 > 0,0018 em MAX DISPLAC e a OPT recomeça) até o walltime, sem `OPT END`. Classes OK tiveram no máx. 5. Guard: encerrar após 8 e fazer SP+`GRADCAL` na última `optc`.
- **Matar por cwd com link simbólico:** `readlink /proc/PID/cwd` devolve o caminho real; comparar com `$PWD` do link nunca casa (divergência detectada no ciclo 55 e SCF até 1096). Usar `readlink -f` e filtrar por `/proc/PID/comm`.
- **Walltime em OPTGEOM:** `fort.9` fica com 0 B; a densidade do último ponto está no `fort.20`. Copiar `fort.20`→`fort.9` antes do restart, não usar a densidade da geometria inicial.
- **(2026-12-31, bohr 367863) Lote idempotente não recupera classe travada:** `fcc_oh1_06/08` (MAX GRADIENT congelado, energia alternando 0,1–0,3 mHa, `PXK TOO SMALL` ou SIGSEGV) já tinham `RESTART`+`NOGUESS`; reenviar repetiria o estado e gastaria horas da rodada. Antes de reenviar, ler MAX GRADIENT por ponto: se travado, refazer a→b→c da `optc` de menor E+D3 (sem `RESTART`) e pôr a classe no fim da lista (resultado pendente, job 369186).
