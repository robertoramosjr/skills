# Armadilhas, custos e ambiente
> ➡️ Antes de adivinhar: `Turbomole_Manual_8-0.md` (mesma pasta) — `grep -n -i <keyword>`.

Cada item veio de um erro real (TURBOMOLE 7.8.1 em `access`, 2026-08→10). Se descobrir uma nova, **acrescente aqui** com a data.

Conteúdo: [define](#define-e-input) · [Funcionais/TD-DFT](#funcionais-e-propriedades) · [Estado e cascata](#estado-sujo-e-cascata) · [SLURM](#slurm-e-ambiente) · [Custos](#custos) · [Versões](#versões-do-turbomole) · [Newton-X/scan](#scan-relaxado-e-newton-x)

## define e input

- **`define` de camada aberta tem um prompt a mais (2026-12-22, access):** após aceitar a ocupação vem `WRITE OUT NATURAL ORBITALS? (n)`; sem responder `n`, os comandos seguintes (menu `dft`) se perdem e o `control` sai sem `$dft`, sem erro. Validar `$dft`, `$uhf` e `$jbas` no `control`. `$jbas` só aparece com `ri / on` no `define`. Ex.: `scripts/setup_dscf_ip_ea.py`.

- **Dois prompts em branco no início**, não um: "skip reading defaults from another control file" e depois "INPUT TITLE". Mandar só um desloca todo o resto e consome `a coord` como título → "NO ATOMS, NO MOLECULE" (que não é problema do formato do coord).
- Geometria (`a <file>`, `*`): responder `no` para coordenadas internas se o estudo é em Cartesianas (convenção do Paper 1).
- Trocar base: `b` → `all def2-SVP`; "change atomic attribute data" = `y`; 1 confirmação "skip to library" por elemento; 9× `d` (jbas/jkbas/cbas × c,h,n); mos antigos inválidos → `y` + `eht`. `$rik`/`$jkbas` **sobram** → `sed -i '/^\$rik/d;/^\$jkbas/d'`.
- Sessões abortadas do `define` escrevem parcial no disco; ele re-injeta `$drvopt/$forceupdate/...` sempre → filtrar. **Resetar `control`, `basis`, `auxbasis`, `mos` limpos a cada tentativa.**
- Automatizar `define`/`icinp`: **stdin via arquivo + `timeout`**, nunca heredoc cego; input curto → loop infinito de menu (milhões de linhas). Use `pexpect` com PTY (piping simples dá ordem de prompts enganosa). Contar prompts lendo o log completo; o nº varia com o estado do `control`.
- `$rij` tem de ser adicionado ao `control` explicitamente se o `define` não ligou; inserir **antes** de `$end` (o Turbomole ignora tudo depois). Sem ele: "Option $rij not found!".
- `$end` ou data group sumindo: edições manuais (`cat >>`, `sed`) devem ficar **antes** do `$end`.
- `escfrisprep -m ris`: exige `$rik` + `cbas`; troca aux basis por 1 s/átomo; backups `control_ris_backup`, `auxbasis_ris_backup`.
- Sem `RDKit`/`OpenBabel` na base: moléculas pequenas = xyz à mão; `xyz_to_coord.py` converte.

## Funcionais e propriedades

- **RI-K obrigatório para híbrido global** (PBE0/B3LYP) em `ridft`/`escf`: sem `$rik`, 1 iteração SCF > 3 min (HSE06 com `senex`: ~35 s). Habilitar via `define` (menu `rijk` → `jkbas`).
- **CAM-B3LYP rejeita RI-K** ("range-separated hybrids not possible with RI-K!") → `senex` (`define`: `senex` → `on` → `n` gradiente → `y` CPKS). SCF ~6 min + escf ~20 min single-thread.
- **`egrad` não aceita `$rik`** (nem com ris/TDA): `Cannot allocate array temporary - out of memory` em `escf_cc_setup_`; independe de `$maxcor`/`$rpacor`/mem. Só RI-J.
- Keywords: B3LYP = `b3-lyp` (hífen); CAM-B3LYP = `cam-b3lyp`; não há ωB97X-D (`wb97/wb97x` com `dftd3bj=0`, ver `parameter/DFT-functionals.xml`).
- TDA = `$scfinstab ciss`; RPA = `rpas` (toggle no menu `ex`; sair com `*` ×3 + `y` para denconv). UHF = `urpa`.
- `$soes` = **contagem** por irrep (`a 30`), nunca faixa `1-30` ("could not read number of excitations").
- `egrad`: estado seguido = `$exopt n` (senão o maior de `$soes`).
- `ridft -proper` só gera `td.cub` com `$pointval fmt=cub`; depois de gerado o grid explícito fica no `control` e faz **todo** `dscf -proper` recalcular ~2,35 M pontos (travou). `$pop` + `$pointval` juntos duplicam o cubo caro → `$pointval` em arquivo separado, injetado só após o `dscf -proper`. **Não** usar `sed '/^\$pointval/,/^origin/d'` (apaga até EOF e perde `$end`).
- Banners "ended normally/abnormally" vão para **STDERR**; stdout: `ridft : all done`, `escf : all done`. `aoforce`: `"aoforce ended normally"`.
- r2SCAN-3c: sem `aoforce`/`escf` (ver `conformer-funnel.md`). Base **def2-mTZVP** (não "mTZVPP"), atribuída à mão.

## Estado sujo e cascata

- `escf` morto deixa `$actual step escf` → `aoforce`/`dscf -proper` seguintes morrem com `CONTRL dead = actual step`, "terminam" em 0–17 s com exit 0. **Tempo de estágio ≈ 0 s = falha.** Fix: `actual -r`.
- **Reenvio após `escf` abortado (2026-10-23, metal-complexos `mc_stab`):** o `escf` com `$soes` inválido deixou `$actual step` no `control`; o reenvio com `$soes` corrigido morreu em 4 s (`sacct` COMPLETED, exit 0) porque o `ridft` seguinte recusou (`data group $actual step is not empty`) e o `escf_stab.out` visível era o antigo. Corrigir a causa **e** rodar `actual -r` em cada pasta antes do `sbatch`; `job_stability_test.sh` já faz `actual -r` antes do `ridft`. Após `sbatch`, conferir `squeue` e o `ridft_ref.out` novo (mtime) antes de registrar como rodando.
- **Gate de estabilidade, resultado e armadilha de validação (2026-10-23):** `job_stability_test.sh` marcava `STAB_FAILED` em escf perfeito porque procurava `escf ended normally` (não impresso aqui) → validar por `escf : all done`. `escf` imprime `SCF energy hessian eigenvalue:` (menor autovalor por irrep) e `WARNING! TRIPLET INSTABILITY DETECTED!` (+ `generating UHF start MOs`, escreve `alpha`/`beta`) quando negativo. `$scfinstab urpa` + `$soes all 1` funcionou no UHF (Cu), imprime só `IRREP Vector Eigenvalue` (sem a linha `hessian eigenvalue`). Ni HSE06: tripleto −0,0153 (instável), singleto +0,077; Zn +0,12/+0,064; Cu urpa +0,0496.
- `aoforce` morto por walltime deixa `$actual step force` → `actual -r` antes de retomar.
- **`$actual step` herdado por geradores de continuação (2026-10-16, azobenzeno SH):** ao montar um `control` novo a partir do de uma corrida que morreu (`ridft`/`dscf` com SIGSEGV), filtre também `$actual` (e `$last step`); senão a continuação morre em 2 s com `*** longjmp causes uninitialized stack frame *** ridft_omp terminated`. A mensagem do `jobex` ("missing input files … rerun define") é genérica e engana: olhar `job.last`/`jobex.out` e `grep '^\$actual' control`. *(correção do gerador em `scripts/prepare_tm_s0_continuation_v2.py`; confirmação em cluster pendente quando escrito)*
- Script que segue para escf/aoforce mesmo com `jobex` não convergido (só WARNING) produz resultados pós-jobex **inválidos** — sempre `exit 1` sem `GEO_OPT_CONVERGED`.
- `jobex` sem `-c` = **100 ciclos**. Geometrias vindas de VASP/substituição atômica precisam de `-c 1500`.
- `GEO_OPT_FAILED` (cap) é informativo: `rm GEO_OPT_FAILED not.converged` (guardar o `jobex.out` antigo) e reexecutar — o `jobex` continua do `coord` atual, não do zero. Scripts de array devem fazer isso sozinhos (modelo: `job_water_reopt.sh`).
- **Cap de triagem vazando para produção (2026-10-15, Paper 2):** a reotimização r2SCAN-3c/COSMO dos 343 sobreviventes em água foi submetida com `jobex -c 40` (herdado da lógica de triagem `-c 10`). `sacct` deu 343/343 COMPLETED, exit 0, mas **todos** com `GEO_OPT_FAILED` após 41 ciclos; energia ainda caindo ~0,1 kcal/mol a cada 5 ciclos (pior 0,3), comparável a kT → pesos de Boltzmann inválidos. Regra: **toda otimização cuja energia/geometria alimenta G, pesos ou espectro é produção → `-c 800`**; cap baixo só para ranking descartável. Ao "terminar", contar `GEO_OPT_CONVERGED`/`GEO_OPT_FAILED` por diretório — nunca concluir pelo `sacct`.
- **Medir quão perto do critério um job capado ficou** (decide se vale continuar): `energy` (ΔE nos últimos 1 e 5 ciclos, drift total ciclo 1→último) + bloco `CONVERGENCE INFORMATION` do `job.last` (quais dos 5 critérios estão `yes`). Em rotores prenila o gradiente máximo passa antes (~50–80 %) e os **deslocamentos** são os últimos a convergir. Pronto: `python3 ~/work_turbomole/scripts/reopt_convergence_report.py reopt/* [--csv out.csv]` (resumo por grupo: convergidos/capados, |ΔE5|, drift).
- **`aoforce` "ended normally" com hessiana corrompida (2026-10-15, ferulato ácido, HSE06/def2-TZVP, carga −1, 8 SMP):** CPHF convergiu, geometria sã, mas `hessian` com elementos ~5e2 (normal < 1), `vibspectrum` com `**********` nas frequências e o `freeh` "não parseou" (falha só aparece aí). A contagem de imaginárias por `awk` dá número sem sentido (27). Detecção: `grep -q '\*\{10\}' vibspectrum hessian` → falha (já em `job_reference_compound_pipeline.sh`). Fix: mover `aoforce.out hessian vibspectrum vib_normal_modes dipgrad` e saídas do freeh para `failed_aoforce_<data>/` e rodar `aoforce` de novo (o `jobex` convergido é reaproveitado). Causa raiz não identificada (a base −2, mesmo setup, saiu normal); resultado da reexecução `5272825` a registrar aqui.
- UHF (Cu): `rpas` → "NOT IMPLEMENTED FOR UHF" → `urpa`; o template detecta `$uhf` no `control`.

## SLURM e ambiente

- Jobs só sob `/home/rramos/work_turbomole/...` (nós não veem `/tmp` nem o scratchpad do Claude → morre em 0 s sem `job.out`/`job.err`).
- Listas de jobs de array: FS compartilhado, caminho absoluto, `sed -n "${SLURM_ARRAY_TASK_ID}p"`.
- `sacct` com exit `78:0`/`0:53` sem outputs = falha de início; checar arquivos (NFS atrasa).
- Login node: OOM/lento. Validar pequeno; escalar por `sbatch --array=1-N%25`.
- Partições `access`: `short` 1 d, `medium` 7 d, `long` 30 d, `gpu`; conta `laser` única. `coaraci`: nó inteiro por job (48 núcleos/nó, tarefas×threads = 48), partições `par48-x` (3 d), `par480-x`, `teste`, `gpu-x`; array desperdiça nó.
- Conda: função de shell `conda`, sem `mamba`. Módulos: `xtb/6.6.1`. Envs: `paper2_funnel`, `veusz_env`, `vasp_env` (rdkit/ase/povray), etc.
- Rodar `find /` estoura o timeout — limitar profundidade.
- Locale pt_BR: `printf "%.2f"` com vírgula → pastas erradas; usar literais / `LC_ALL=C`.
- Monitores em background morrem ao fim da sessão — reconferir com `squeue`/`sacct`.

## Custos

Âncoras medidas (estimar para cima; reportar ao usuário antes de submeter):
- 46 átomos, HSE06/def2-TZVP, 16 núcleos SMP: `aoforce` ≈ 1 h; reconvergência `ridft` ≈ 1 min.
- r2SCAN-3c/def2-mTZVP, 8 threads: 17–25 s/ciclo (~3–5 min p/ 10 ciclos).
- HSE06 com ~100 átomos (metal-complexos): ~1000 s/ciclo (RSH); PBE ~125–150 s/ciclo; PBE0 (RI-K) 8–18 **h**/ciclo → inviável; `aoforce` PBE Ni = 48 h, HSE06 estoura 3 d.
- Moléculas pequenas com rotores (2,6-DMP): ~12+ núcleo-h em 85–100 ciclos cartesianos — estimativa inicial de 0,5 estava 20–40× baixa. `aoforce` de ferulato estourou 3 h com 4 cpu.
- Walltime de 3 d estoura rotineiramente em `jobex` HSE06 e em `aoforce` de sistemas grandes.
- `cosmo ridft` ≈ 0,5 núcleo-h/confôrmero (46 átomos); escf-only HSE06 ≈ 7,8 núcleo-h/confôrmero.
- r2SCAN-3c/def2-mTZVP **+ COSMO**, 46 átomos, 8 SMP: **~35 s/ciclo** (21–30 min para 41 ciclos; COSMO encarece ~1,5× o vácuo) → ~3 núcleo-h por 40 ciclos/confôrmero. Partindo de geometria CREST/ALPB, 40 ciclos baixam ~2,3–2,6 kcal/mol e **não bastam**: orçar a reotimização em solvente para centenas de ciclos (343 conf. ≈ 1–3 mil núcleo-h).

## Versões do TURBOMOLE

- 7.8.1: `~/software/TURBOMOLE` (produção, NTO via `proper`/`dftnto`). 8.0.1: `~/software/TURBOMOLE801` (access) e `~/software/TURBOMOLE` + `~/software/turbomole_env.sh` (coaraci, user `roarj`) — **só smoke-test** (H2O ridft+egrad); não afirmar validada para produção, azobenzeno ou Newton-X (NX lê a versão do nome de `TURBODIR`).
- `tm2molden` pede 2 linhas em branco (nome + confirmação Y/N).
- O `job.pbs` antigo nas pastas é enganoso: o cluster é SLURM.

## Surface hopping nativo do TM (`frog`, `jobex -ri -ex -md`, 2026-10-16)

- **Classifique cada trajetória por TEXTO e em 4 estados, nunca só pela geometria final:** `hop_ok` (`event: hop` no `event.yaml` + S0 ≥ 20 fs), `no_hop` (rodou até o fim em S1), `died_S1` (sem salto e `jobex.out` termina em `ended abnormally`), `died_S0` (salto mas a continuação em S0 morreu cedo). Um `classify` que olha só o |CNNC| final rotula como "trans-like" trajetórias que nunca saltaram. Implementação: `scripts/summarize_sh_traj.py`.
- `mdmaster` `$nsteps` é reescrito pelo `frog` como **passos RESTANTES** (400 → 144 após 256 passos); não é teto. Não deduza tempo de simulação dele.
- Em diretórios JÁ rodados `coord` é sobrescrito a cada passo: para conferir a IC use o 1º quadro do `mdlog.1` ou um diretório virgem.
- Rendimento/fração de troca: denominador = só `hop_ok`; `no_hop`/`died_*` contados à parte (`scripts/aggregate_sh.py`, IC de Wilson).

## Scan relaxado e Newton-X

- `scanprep`: `$constraints` `tors c5 n23 n24 c8 start= end= stepsize=`; auto-detecta `$soes` → `jobex -ex`. Sem `-c` = rotação rígida do ponto de partida (colide anéis p/ CNNC baixo). Com `-c`: `concatenated_scan.sh` (`dfne` re-roda `define` por passo; `continue` dentro da função pula o for → `cd` falho e execução continua na pasta pai). Retomar = script com `j='<último_ok>'` e `scan_list` reduzida.
- Newton-X 26a: `icinp` opção 1 (IC): 20 respostas (`1,,2,,N,,,,,,n,1,,3,,,2.1,,`) sem prompt "parallel" (não existe na 26a), sair com `3`; `initqp_input` velho pergunta "delete old" e desalinha; `turbomole.par` fica vazio; JOB_AD = template TURBOMOLE (control/basis/auxbasis/mos) e o NX adiciona `$exopt`/gradiente sozinho; prog `2.1` = TURBOMOLE TDDFT; `split_initcond.pl` → `initcond.pl` por pasta → `merge_initcond.pl` (refazer apaga `INITIAL_CONDITIONS`/`I_merged` antes); `system("clear")` em `title()` foi neutralizado; `initcond.pl` roda ridft+escf e **descarta `escf.out`** (dados em `TEMP/exspectrum`/`initcond.log`); sondar com `< /dev/null` cria lixo (`I1/I2`, `I_merged`). Detalhes: nota `azobenzeno-b1-surface-hopping` no cofre.

## Metal-complexos (Cu/Ni/Zn × PBE/HSE06/PBE0, 2026-09→10)
- **Estabilidade/BS nunca foi rodada nos metal-complexos (apontado 2026-10-19):** Ni/Zn/Cu HSE06 foram otimizados, NumForce e `pop` concluídos sem teste de instabilidade/broken-symmetry; as cargas do metal divergem muito entre métodos (Cu: Mulliken 0,04 · Löwdin 0,12 · NPA 1,36 · PABOON 0,74/0,86), em parte por definição. Até o gate (SKILL regra 7) ser feito, geometria/freq/cargas deles são provisórias.
- Template não punha `$pop` no `control` → `dscf -proper` final sem Mulliken/SEN; fix: `$pop mulliken loewdin nbo paboon` e reinserir antes do `dscf -proper`.
- `urpa` para UHF (Cu doublet); `$pointval fmt=cub` obrigatório no template (senão Bader falha silencioso: `td.cub does not exist`).
- `jobex -c 1500` para geometrias vindas de VASP/substituição atômica (o gradiente cai monotônico; só faltava iterar).
- Sistemas de ~100 átomos: `aoforce` PBE ≈ 48 h; HSE06 estoura 3 d; PBE0 (RI-K) inviável (8–18 h/ciclo). Na coaraci pedir nó inteiro (48 núcleos) e retomar só do rabo (`job_resume_force_pop.sh`).
- Cubo `fmt=cub` perde caroço de átomo pesado (Ni-PBE 331,88 vs 334,00 e⁻): cargas de Bader de metais não confiáveis nesse grid.

## Vários cálculos no mesmo nó (coaraci, 2026-10-14)
- **`TURBOTMPDIR=/tmp` com nomes FIXOS** (`diff_densmat`, `olddensmat`): 2+ `ridft` no mesmo nó se contaminam (um UHF morreu com `forrtl severe (67)` por arquivo escrito por outro; um RHF de mesmo tamanho poderia ler errado em silêncio). Fix: `TURBOTMPDIR` privado por diretório de cálculo. `NumForce` já zera `TURBOTMPDIR` nos workers, mas **não** no `ridft` de referência.
- Estágios **idempotentes** (pular o que já foi validado por texto e é mais novo que `GEO_OPT_CONVERGED`; marcadores `.stages/{ALL_DONE,FAILED}`; `actual -r` e restaurar `control.pre_proper` no início) tornam fácil retomar após TIMEOUT. Quando o `aoforce` analítico não cabe em walltime: `NumForce -central` (retoma sozinho de `numforce/KraftWerk`). Dividir o nó entre cálculos com `taskset` em faixas disjuntas (3×16).

## Bader: resolução do cubo (Ni HSE06, 2026-10-14)
- m4/m5 é grid XC e **não** muda o cubo; espaçamento padrão de `$pointval fmt=cub` = 0,20 bohr (caixa = molécula ± ~3,5 bohr).
- Referência 334 e⁻: 0,20 original → 330,39 (Ni +2,47); 0,20 com origem deslocada → 335,22 (Ni +0,20); 0,10 → 333,36 (Ni +1,72). **O erro não é sistemático**: depende de onde o grid cai no pico 1s do caroço (all-electron). Carga de Bader de metal nesse cubo não é confiável; se 0,05 não convergir, Mulliken/Löwdin/NBO ou Multiwfn (bacia com refinamento atômico). Coaraci não tinha `bader` instalado.

## Multiwfn `DOS_curve.txt` com ≥2 fragmentos (2026-10-16, azobenzeno)
- A coluna 3 é o **OPDOS** (frag. 1×2, negativo por natureza), não um fragmento; valores negativos **colam colunas** (`29.468172-1019.275168`), então `split()` e `np.loadtxt` falham/leem errado. Ler por largura fixa (energia 10 chars + campos de 12): `parse_dos_scpa.py --opdos --energy-au --scale 10` (`--scale 10` = convenção do parser Becke, scale ratio 0,1). Sempre conferir soma dos fragmentos = TDOS.
- Becke e SCPA resolvem o PDOS negativo do Mulliken (`$pop mo dos` é Mulliken fixo no TM); Becke não separa s/p, SCPA sim.

## coaraci: GPU, arrays, espectros (2026-10-17, Ni-singleto HSE06)
- **Sem job array na coaraci** (usuário, 2026-10-17): cada tarefa do array ocupa uma vaga de fila e as filas dele são limitadas. Rodar **sequencial em 1 job** e auto-encadear com `--dependency=afterany:$SLURM_JOB_ID` (modelo: `job_metal_complex_trio.sh`). Isto vale para qualquer script novo na coaraci (vale também onde a regra 0.2 do SKILL.md fala em array).
- **aoforce em GPU** (`source ~/software/turbomole_gpu_env.sh`, fila `gpu-x`, 1 A30 + 16 núcleos): Ni HSE06 67 átomos, 3h07 (vs >3 d em CPU/NumForce); energia/vibspectrum iguais à CPU no Ni(CO)4 (fp32 e fp64). Rodar numa CÓPIA do diretório. Cu (UHF) em GPU ainda não validado.
- **Raman DFT**: `aoforce` só dá IR (coluna RAMAN do `vibspectrum` = regra de seleção). Intensidades: `egrad` com `$scfinstab polly` + `intense` (validado Ni(CO)4: 24 s). Antes de `egrad`, tirar `$scfinstab rpas`/`$soes` da cópia (senão `$scfinstab` duplicado). NÃO fazer diferenças finitas da polarizabilidade (342 pontos ≈ 63 h de GPU) — a rota analítica custa ≈ 1 aoforce.
- **`tm2molden`**: 1º prompt = NOME DO ARQUIVO DE SAÍDA (padrão `molden.input`), não o `mos`; responder com linhas em branco. Digitar `mos` nele pede para sobrescrever o próprio `mos`.
- **`vib_normal_modes`/`hessian`**: linhas de largura fixa (`i3 j2` + 5 valores; `535` = linha 5, bloco 35), logo `split()` quebra. Modos = deslocamentos cartesianos de norma 1; massa reduzida = Σ m·L². Polarizabilidade do `escf` (polly) em bohr³, tensor em "electronic polarizability :".
- **Multiwfn DOS em batch** (menu 10): `8` (eV) · `2` faixa+passo · `3` FWHM · `0` plota · `3` exporta `DOS_curve.txt`/`DOS_line.txt` · `0` · `-10`. Script: `scripts/tm_dos.py` (HOMO/LUMO e gap incluídos).
- **UV-vis**: o `exspectrum` só vai até o último estado do `$soes`; abaixo disso o espectro ampliado não é confiável (Ni: 30 estados, até 283 nm). `scripts/tm_spectra.py` (IR + UV-vis).
- Termoquímica: o Hessian da GPU basta para `freeh` (entrada em branco, 298,15 K, 0,1 MPa); sem imaginárias no Ni (menor modo 32 cm⁻¹).


- **2026-10-17 — `vib_normal_modes` é largura fixa** (componente cols 1-3, bloco de 5 modos cols 4-5): a partir do bloco 10 os campos se encostam (`  710`) e `split()` descarta a linha. Leitor antigo do `ir_mode_assign.py` lia só 45 modos (moléculas com >15 átomos); picos acima do modo 45 nunca eram rotulados. Corrigido; leitor novo valida 3N×3N. Figuras de IR geradas antes disso precisam ser refeitas.

## Validar `dscf -proper` por "dscf : all done" (2026-10-17, metal-complexos)
`run_metal_complex_stages.sh` marcou `.stages/FAILED` em Ni/Zn com `pop.out` válido: "ended normally" vai ao stderr, no stdout só `dscf : all done`. Qualquer `fresh_ok` sobre `.out` deve usar esse padrão; um FAILED falso derruba o sucessor do trio (round 2 abortou).

- (2026-10-19) SH nativo: `maxlog` do `mdmaster` ($log_history) NÃO controla os grupos de SH ($population_el, $prob_fssh, $sh_coeffs, $egradmon têm `maxlog= 256` no próprio control). Subir só o do mdmaster não evitou a morte dos trans no passo 256 (control truncado, 5/5). Teste de hipótese de log-rolagem tem de mudar TODOS os maxlog.
- (2026-10-19) SLURM COMPLETED ≠ trajetória boa: jobs de SH saem com exit 0 mesmo com SIGSEGV no S0; validar com `summarize_sh_traj.py` (status hop_ok). `$actual step ridft` residual não é a causa única do SIGSEGV pós-salto (gerador v2 ainda morre no 1º quadro de S0).

## SIGSEGV determinístico do `ridft` com COSMO numa geometria (2026-10-21, artepilina B c0026)
`jobex` morre com `forrtl: severe (174) SIGSEGV` em `vcl_ll_cos`/`vspdf_cosmo` (cavidade COSMO) e o jobex reporta só "ERROR in dscf step". Reproduz em serial e com `OMP_STACKSIZE=4G`, então NÃO é thread/stack/estado sujo: é a geometria exata do ciclo (já havia ocorrido no ciclo 49 do mesmo conformero). Correção que funcionou: ruído de ±1e-3 bohr em todas as coordenadas do `coord` (backup antes), `rm GEO_OPT_FAILED not.converged` e reenviar; E muda ~1e-5 Eh. Diagnóstico barato: `ridft` único em cópia (control/coord/basis/auxbasis/mos) via sbatch, 3–5 s por teste. Sempre ler `jobex.out` (o SIGSEGV está lá, não no `slurm_*.error` vazio).

## Formato de `vib_normal_modes` e G_térmica por xtb (2026-10-21, Paper 2)
- `vib_normal_modes` do `aoforce` é **largura fixa**: coordenada (i3), bloco (i2), até 5 valores por linha (5 modos/bloco, 3N linhas/bloco). Em 3 dígitos as colunas colam ("110" = coord 1, bloco 10): `split()` falha; usar `line[:3]`, `line[3:5]`, `line[5:]`.
- Fonte barata de G_térmica sem `aoforce`: `xtb mol.xyz --gfn 2 --chrg Q --bhess` (mRRHO de Grimme, funciona fora do mínimo xtb; o `--hess` puro pode dar imaginárias). `xtb` 6.6.1 vem em `$TURBODIR/bin/<sys>/xtb`. NumForce só tem níveis scf/ri/mp2/cc2/rirpa (manual §15 L8528); `freeh` é RRHO puro (L8520). Validar contra `freeh` HSE06 antes de usar (piloto Paper 2, `5292001`).
- `aoforce` HSE06/def2-TZVP, 46 átomos, 16 CPUs: 1 h 43–1 h 55 medidos (≈27–31 núcl-h); exige mínimo do MESMO nível (reopt HSE06 em gás antes se a geometria é r2SCAN-3c).

- 2026-10-21 (coaraci): `$gpgpu` no `control` faz o binário CPU abortar ("NO GPU FOUND", egrad ended abnormally em 3 s). Ao migrar uma cópia de dir GPU para CPU/par48-x: `sed -i '/^\$gpgpu/d' control` (feito em `job_raman_egrad_cpu.sh`). par48-x não tem GRES GPU: job com `gres/gpu` movido para lá fica `PENDING (BadConstraints)`.

- (2026-10-22) SH nativo, reinício de MD: `jobex -ri -ex -md` com `nextstep=ridft` e `$nsteps N` retoma bem uma trajetória curta (127→131 quadros, control íntegro; 7.8.1). O 1º `ridft` do passo dscf-like pode sair "ended abnormally" sem impedir os ciclos. Snapshot de 256 ciclos (todos os `maxlog`=256 cheios) trunca o control para ~173 linhas no 1º `egrad` mesmo com `ridft` manual e `nextstep=egrad`; rota, tamanho do control e versão (7.8.1/8.0.1) não influem. Nenhuma corrida passou do ciclo 255 com `maxlog`≠256 (rolagem não descartada).

## Espectros/DOS/estabilidade em metal-complexos (2026-10-22)
- **`exspectrum` com blocos anexados:** o `escf` acrescenta em vez de sobrescrever; o arquivo pode ter 2+ cabeçalhos `# Excitation spectrum` (geometria antiga + válida). `tm_spectra.py` soma tudo (curva dobra, estados repetidos). Conferir `grep -c "^# Excitation" exspectrum` e usar só o último bloco (`awk '/^# Excitation spectrum/{n++} n==K'`).
- **`tm_dos.py` em UHF:** o gap por `levels[nocc]` sobre α+β misturados é errado (Cu: 3,28 eV vs 2,505 eV real); `nocc` de camada fechada = nº de elétrons/2 (Zn 168, Ni 167: conferir `$closed shells`). Desde 2026-10-22 o script lê os níveis α/β do molden (gap por spin e global) e reconstrói o TDOS (o do Multiwfn em UHF não bate; no RHF a razão é constante 0,3133).
- **`freeh` fora do PATH** sem `source ~/software/turbomole_env.sh`; prompts `\n\n\nq`. Rodar em cópia (`thermo/freeh_<X>/`).
- **Gate de estabilidade:** manual §8.4.5 só documenta camada fechada (`$scfinstab singlet|triplet` + `$soes all 1`; `$start vector generation` gera MOs BS). `urpa` para UHF não está no manual (ainda não testado). Scripts: `setup_stability_test.sh` + `job_stability_test.sh` (repo `turbomole`).

- (2026-10-23) `aoforce` com modo imaginário (trans-azobenzeno CAM-B3LYP/TZVP, −33,7 cm⁻¹): ponto de sela mesmo com `GEO_OPT_CONVERGED`. Deslocar com `scripts/displace_along_mode.py --mode 1 --max-disp 0.4`, limpar `control` (remover `$grad`/`$hessian`/`$vibrational`/`$optinfo`/`$hessapprox`/`$subenergy`/`$pop`), `actual -r` e reotimizar. `job.sh` já avisa "WARN imaginary mode" em `lowest_modes.txt`.
- (2026-12-24) **`vib_normal_modes`: o modo k é a COLUNA k** da matriz 3N×3N (1º índice da linha = componente cartesiana, não o modo). `displace_along_mode.py` lia por linha e deslocava numa direção errada (corrigido só na harpia, ainda sem commit; conferir cópias em outros clusters antes de usar). Conferência: nos modos 2–7 de um mínimo (ou sela) as distâncias interatômicas não mudam em 1ª ordem. Em shell: contar imaginárias só em linhas com simetria `a` (`awk '$2=="a" && $3+0<0' vibspectrum`), senão `-0.00` entra na conta.

- **Check de imaginária no `job.sh` ignorava o modo 1 (2026-10-24, azobenzeno trans CAM-B3LYP):** `awk '$1>6'` pressupõe 6 modos de translação/rotação nulos primeiro, mas o `vibspectrum` lista a imaginária como modo 1 (os −0,00 vêm depois). O job saiu `ALL_OK` com −32,87 cm⁻¹. Use `awk '$1 ~ /^[0-9]+$/ && $3+0 != 0 {print $3}' vibspectrum | sort -g | head -3` e olhe também o modo 1 a olho. Além disso, `gridsize m4` não é recomendado para híbridos/resposta (manual 8.0 l.3888): para `aoforce` de modo mole, testar grade `4` + `$denconv 1d-10` + `$forceconv 7` antes de concluir que a imaginária é real.
- 2026-10-29 Upload Zenodo (arquivos de GB) com `urllib` cai com `SSLEOFError` e deixa o rascunho vazio; usar `requests` em streaming com retry/backoff e testar antes com o menor arquivo no login node (`zenodo_upload.py`, job 5309381→5309408).

## ricc2 / define (2026-11-03, Paper 2 v12)
- `$excitations`: `spectrum states=all operators=diplen` na MESMA linha do `irrep=` é ignorado em silêncio (sem f no output). Usar linha própria e `npre`/`nstart`: `irrep=a  multiplicity=1  nexc=8  npre=9  nstart=11` + ` spectrum  states=all  operators=diplen`. Funciona também com `$reaction_field post-SCF ccs-like` (COSMO-ADC(2)/CC2, refind default 1,3).
- COSMO pós-SCF: o quadro "SUMMARY OF RELAXED EXCITATIONS" sai vazio; as energias verticais estão nas linhas `Energy:` por estado.
- `define` do template HSE06 não grava `$jbas`; o ridft lê o RI-J da biblioteca mesmo assim (def2-TZVPD não tem jbas próprio: pôr `jbas = def2-TZVP` por elemento).
- `setup_hse06_tzvp_template.py --basis` (default def2-TZVP). Custo ADC(2)/CC2 def2-SVP COSMO: 19 átomos/3 raízes ≈ 0,6–0,75 núcleo-h.
- Shell: `pkill -f <script>` casa a própria linha de comando e mata o shell; `cat > arq` sem stdin trava o comando.
- **`displace_along_mode.py` lia o `vib_normal_modes` com colunas trocadas (2026-11-03, azobenzeno trans):** o formato é `<modo> <bloco> v1..v5` (col.1 = MODO 1..3N, col.2 = pedaço de 5 componentes cartesianas, ceil(3N/5) linhas por modo); o script tratava col.1 como bloco. Os deslocamentos de t1/t2 e a varredura ±1/2/3 bohr (jobs 350–370) usaram vetores embaralhados (curvatura ~300× a esperada). Corrigido em `scripts/displace_along_mode.py`; refazer qualquer deslocamento anterior a 2026-11-03.

## escf "all done" sem convergência (2026-11-04, Paper 2 difusas TZVPD)
- `escf` imprime `escf : all done` mesmo com "Warning! No convergence within 35 iterations" (Davidson, p.ex. 24/30 raízes, resíduo ~9e-4) e **não escreve `exspectrum`**. Marcador `ESCF_DONE` baseado só em "all done" dá falso positivo (2 de 12 conformeros D/N em `todo_v12/diffuse`). Validar com `! grep -q "No convergence" escf.out` **e** existência de `exspectrum`. Rerun: `$escfiterlimit` maior (manual §`$escfiterlimit`) e `$scfiterlimit 1500` (regra 10; os jobs difusos haviam saído com 150).
- **Imaginária do `aoforce` pode ser artefato da Hessiana analítica (2026-11-04, azobenzeno trans, CAM-B3LYP-D3/def2-TZVP, TM 8.0.1):** a sela "−23 cm⁻¹" (mesmo com `GEO_OPT_CONVERGED`, grade 5/6/7 e `statpt` com Hessiana exata, que NÃO a eliminam) NÃO é sela: `NumForce -ri -central -d 0.02` dá 66 modos reais (o mesmo modo com +89,0; overlap 0,97 entre autovetores ponderados por massa das `$hessian (projected)`). Teste decisivo, 18 pts × ~3 min: deslocar SÓ ao longo do modo (`q_mw` em amu^½·bohr, `dx=q·v/√m`, q=±1,2,3), `ridft`+`rdgrad`; ΔE sobe nos dois sentidos e k=(g₊−g₋)/2q (g de `$grad` do `control`; `rdgrad` não cria arquivo `gradient`) extrapola a ω≈+89 cm⁻¹. Antes de "deslocar e reotimizar" (gotcha de 2026-10-23), fazer esse teste; se ΔE(±q)>0, usar NumForce p/ ZPE/G e Wigner. Causa raiz não isolada (kernel CAM-B3LYP? RI? grade?). Não usar as varreduras `sweep_*` de 2026-11-03: deslocamentos com vetores errados (ver gotcha acima). Evidência: `azobenzeno/azo_trans_t4_curvA/`, cofre `_log/azobenzeno.md` 2026-11-04.
- **Trocar de funcional copiando um `control` já rodado deixa lixo (2026-11-04, harpia):** o TM grava `$xctype RSH-GGA w= a= b= (not to be modified here)` (e `$esenex`, `$scfinstab`, `$soes`) depois do primeiro ridft/escf com CAM-B3LYP; mudar só `functional` para `b3-lyp`/`pbe0` mantém o `$xctype` e o teste deixa de ser do funcional pedido. Apagar essas linhas (ou gerar com `define`) e conferir `grep -n "functional\|xctype" control` antes do `sbatch`. Nó único na harpia: todas as partições (`par48a/b`, `par16`, `par8`) dividem os mesmos 128 CPU/118 GB; usar a que couber nas sobras (`squeue`/`scontrol show node`), não esperar ganho de capacidade.
- **Memória na harpia (2026-11-04):** limite de **900 MB por CPU** → `#SBATCH --mem` = 900M × `--cpus-per-task` (8→7200M, 16→14400M, 40→36000M); configurações que rodaram: 40 CPU/36000M com `$maxcor 500 MiB per_core` + `$ricore 4000` (ridft/rdgrad/aoforce/NumForce do azobenzeno 24–28 átomos, def2-TZVP). O `define` grava `$maxcor 2500 MiB per_core` (estouraria): reduzir a 500. O nó é um só (128 CPU/118 GB): somar `--mem` dos jobs vivos (3×36000M = 108 GB) antes de submeter mais; o resto fica `PENDING (Resources)`. `/home` 659 GB, sem cota vista (2026-11-04).

## harpia: QoS par16 e python -I (2026-11-05)
- `par16` na harpia tem QoS `harpia_16` com `GrpTRES cpu=16` no total: só 1 job de 16 CPUs roda por vez; `--array=…%2` não paraleliza (o 2º fica `QOSGrpCpuLimit`). Para paralelizar, usar outra partição (par48a/b) enquanto houver CPU ociosa no nó (128 CPU).
- `python3 -I script.py` NÃO põe o diretório do script no `sys.path`: `from tmhess import …` falha. Em scripts nossos que importam módulo vizinho, usar `cd <pasta>; python3 script.py` (o `-I` é só para ler dados não confiáveis).

## ω customizado no CAM-B3LYP e $senex no aoforce (2026-11-06, harpia TM 8.0.1)
- **Editar `$xctype ... w=` não muda ω:** o TM regenera a linha a partir de `functional cam-b3lyp` e roda com 0,33 em silêncio (job 549: 3 casos "ω" idênticos até 1e-8 Eh). Forma certa: `functional cam-b3lyp_own <alpha> <beta> <mu>` (XCFun; CAM padrão = `0.19 0.46 0.33`; TURBOTEST `libxc/short/H2O.CAMB3LYPown.RIDFT`) e apagar `$xctype`. Conferir `omega=`/`Using mu` no scf.out.
- **D3(BJ) não conhece `cam-b3lyp_own`** ("functional name unknown in DFT-D3 BJ"): usar `$disp3 -bj -func cam-b3lyp` (E_D3 idêntica à do CAM padrão). Para outros `_own`/libxc: `-func <nome TM>` ou `--param s6 s8 a1 a2` (último na linha).
- **`$senex` no `aoforce` com CAM-B3LYP deu imaginária espúria** (azobenzeno trans: aoforce −23 cm⁻¹ vs curvatura FD +90; sem `$senex`: aoforce +10,6 = FD +11,2). Para frequências RSH, validar com/sem senex ou NumForce. **`dscf` ignora `$senex`, mas o `aoforce` usa**: tirar RI-J sem tirar `$senex` gera Hessiana sem sentido (milhares de cm⁻¹ imaginários).
- **Mudou ω (ou qualquer parâmetro do funcional): REOTIMIZAR antes do aoforce (2026-11-16, jobs 828/831):** Hessiana na geometria de ω=0,33 deu −64/−49 cm⁻¹ para ω=0,10/0,20 (aoforce = FD, então não é artefato numérico; em ω=0,20 a energia em q=±1,±2 fica abaixo de E0). Após `jobex -c 800` com o próprio ω: +21,1/+19,3 (FD +21,4/+19,6). Sinal de geometria herdada: aoforce e FD concordam, mas em valor imaginário.

## riper (DFT periódico, TM 8.0.1 harpia) — lido no manual 2026-11-12, NADA testado ainda
- **Capacidade (cap. 7 do `Documentation.pdf`):** híbrido global/range-separado **com k-points** listado (`$kpoints nkpoints n1 n2 n3`, Γ-centrada; `kptlines`+`recipr` p/ bandas → `bands.xyz`; `kpath_coord`, `cif2t`); **sem gradiente analítico com híbrido** (híbrido só SP; geo opt/`$optcell` só GGA via `jobex -riper`); só P1; `$riper` `itrunc` (1 TCI, 2 MIC) e `inttolk` p/ exchange periódico. σ do smearing em **hartree** (`$riper sigma`), saída "ENERGY (sigma->0)". Cell opt: `$scfconv 7` + `weight derivatives` no `$dft`.
- **Bases:** `pob-TZVP-rev2` p/ Ag (c/ ECP `pob-ecp-rev2`, `jbas universal-ecp-28`), Se, O; `pob-DZVP-rev2` só Se/O (não Ag); manual recomenda pob p/ periódico. PBEsol não é palavra-chave nativa: `$dft functional libxc 116` + `functional libxc add 1 133` (índices LibXC lembrados de memória, conferir). `b3-lyp` do TM usa VWN5 (≠ Gaussian VWN3).
- **Ainda não provado:** sintaxe `ecp=` em `$atoms` escrito à mão, custo do HFX em 24 át. com Ag, `kptlines` com híbrido. Primeiro teste: `~/work_turbomole/ag2seo3_riper` (job 801). Ler PDF sem `pdftotext`: venv com `pypdf`.

## riper (2026-11-12, Ag2SeO3)
- O "Band gap" impresso no fim do `riper.out` (e "Current HOMO-LUMO gap") pode ser artefato (deu 0,000918 Ha com gap real de 1,87 eV; uma banda com ocupação 0,007). Ler o gap de `riper_bands.txt` (blocos `k-point` / bandas+ocupação): VBM = maior banda com occ>1, CBM = menor sem.
- `jobex -riper -c N`: com `-c 1` valida `$optcell` + `weight derivatives` em ~10 min (a célula é atualizada no `control`). `job_riper.sh` aceita `JOBEX_CYCLES` (padrão 800, regra 10).
- **Opt de célula com smearing pode "convergir" num estado metálico espúrio (job 816, 2026-11-12):** `GEO_OPT_CONVERGED` em 108 ciclos, mas V −6,8 % (CP2K PBEsol −2,2 %), Ag–Ag 3,35→2,80 Å e nível de Fermi dentro da CB só em Γ (banda N+1 com occ 1,77). Depois de todo `$optcell`: rodar `~/work_turbomole/scripts/riper_bandgap.py <dir>/riper_bands.txt --nocc N` (ocupação fracionária ≠ 0 ou bandas ocupadas por k ≠ N em isolante = suspeito) e comparar a célula com o experimental e com plane-wave antes de usar a geometria.
- Base periódica alternativa à pob: `~/work_turbomole/scripts/prune_basis.py` (resolve os `->` da `basen` e remove primitivas soltas < 0,1; escreve `$basis`+`$ecp` locais → `$basis file=basis`/`$ecp file=basis`). def2-TZVP-p01 lida OK pelo riper 8.0.1 (job 819).
- Sem `sigma` no `$riper` = σ 0 (ocupação inteira; manual, palavras-chave do riper).
- **Híbrido no riper exige malha k ÍMPAR em todas as direções (2026-11-16, jobs 862–864):** `nkpoints 2 2 2`/`3 2 3`/`5 3 4` morrem em ~1 s após o screening com `Only odd number of k-points allowed for HF exchange` e `riper ended abnormally` — mas exit 0 → SLURM COMPLETED. Malha de GGA reaproveitada para B3LYP/PBE0/HSE: arredondar para ímpar antes do `sbatch`; o job script deve falhar se `ended abnormally` estiver no `riper.out`.


## `$pointval` em cubo: grade, `origin` e ELF (2026-12-04, harpia TM 8.0.1)
- **A linha ` origin a b c` é aplicada com x e z trocados**, mas o cabeçalho do cubo mostra o que foi pedido: a densidade sai deslocada em relação aos átomos (artepilina: 1,7 bohr; ρ nos núcleos ~0,03 u.a.) e Bader/perfis ficam errados sem erro algum (o nº de elétrons integra certo). Usar `origin 0.0 0.0 0.0` com caixa simétrica e **conferir sempre ρ nos núcleos pesados** (>15 u.a.; `bond_field_analysis.check_alignment`).
- `$pointval elf dens mo 23-81 fmt=cub` + `ridft -proper`: `td.cub`, `te.cub` (ELF), `<N>a.cub` (amplitudes). ELF = NaN onde ρ = 0. 59 orbitais, 46 át., 13 M pontos, 8 CPU ≈ 32 min.

## Pressão hidrostática em molécula — GOSTSHYP (2026-12-04, harpia TM 8.0.1)
- Manual §21.6. Basta no `control`: `$cosmo` / `   gauss` / `   pressure gpa= 60` (sem `epsilon`). Funciona com `ridft`+`$senex`+`$rij`+`jobex` (água e fenol); conferir no `ridft.out` `GOSTSHYP`, `pressure [a.u.]` (60 GPa = 0,002039) e `EGOSTSHYP`. Molécula isolada; analítico de 2ª derivada não existe (só NumForce).
- **Cavidade em molécula grande (2026-12-07, artepilina C, 46 át.):** amplitude negativa com raios padrão (1º SCF, 10 GPa) e com `outeriswigs` + `routf= 0.25` (só após ~20 ciclos de opt). Um SP que passa NÃO valida a otimização. `routf= 0.45` passou do ponto da falha. `routf` muda EGOSTSHYP (~8 % entre 0,35 e 0,45): usar o mesmo em toda a série e declarar. Série que morre assim: `sacct` FAILED, mas os jobs dependentes saem COMPLETED pulando o ponto.
- **Aumentar raios pode não resolver (2026-12-14, artepilina C, 10 GPa):** a amplitude negativa só mudou de átomo (18→17→4→1→40, este um H) com C, C+metilas, todos os C e todos os raios ×1,2. O manual (§21.6, l. 10024) manda aumentar o raio ou ativar `negative_amplitudes` em `$cosmo` (efeito não testado por nós).
- (2026-12-08) Raio C 2,00→2,20 Å (com `routf` 0,45) não bastou: a amplitude negativa passou de uma metila para a vizinha, ~80 ciclos depois, com a opt quase convergida.
- Rampa de pressão partindo da geometria/MOs anteriores: fenol 9–24 ciclos por ponto até 80 GPa. 100/120 GPa não testados (amplitude negativa → aumentar raios em `$cosmo_atoms`).
- **Grade de cubo p/ Bader (medido com a grade ainda deslocada pelo `origin`; revalidar):** 0,1 bohr perde 0,15–0,23 % dos elétrons e inverteu o sinal da variação de carga do H da água (0→60 GPa) em relação a 0,05; 0,06 bohr: erro ≤0,006/50 e⁻ (fenol). Tendências pequenas: conferir contra NPA.
- **Opt cartesiana escrita à mão após o `define`:** `$optimize` precisa de `internal off` + `redundant off` + `cartesian on`; só `cartesian on` → `statpt ended abnormally` (`cortyp: both Cartesian and internal coordinates are active!`).
- harpia: QoS `harpia_8` é `GrpTRES cpu=8` somando **todos os usuários**; `par8` pode ficar `QOSGrpCpuLimit` por job alheio. `scontrol update jobid=… partition=par16` em job pendente mantém a dependência.
- Bader na harpia: `module load modmat/bader/1.05-intel` (sem o módulo falta `libimf.so`).

## TURBOMOLE 8.0.1 no Picasso (2026-12-04)
- Binários `*_gpu`: `ldd` diz `not a dynamic executable` (pilha executável + SELinux), mas rodam normalmente; não alterar o ELF. Libs: `LD_TRACE_LOADED_OBJECTS=1 <bin>`. CUDA 11.8 via wheels `nvidia-cuda-runtime-cu11`/`nvidia-cublas-cu11`.
- `TTEST` precisa de disco local: copiar `TURBOTEST` para `/localscratch/users/$USER` (não `/localscratch/$USER`).
- A100: `TTEST --short gpgpu` 31/33; falham só `Ar.fsCDGW.2c` e `.FP32` (GW).

- **ZPE: `freeh` escala por 0,9914 por padrão** (imprime `zpe=` já escalado); somar frequências do `vibspectrum` dá o valor sem escala. Não misturar as duas na mesma tabela (Ni 1351,5 × 1340 kJ/mol, 2026-12-08).
- **Raman UHF:** `egrad` com `$scfinstab polly` + `intense` funciona em dupleto (Cu(II), 67 átomos, 48 núcleos, ~1,4 h).
- **`riper` aborta (`too long file name in localfile`) com `TURBOTMPDIR` longo** (2026-12-10, 8.0.1): usar caminho curto (`/tmp/<jobnum>/x`).

## SH nativo (frog): continuar em diretório novo (2026-12-12, 8.0.1, bohr)
- **Manter `$tsteps` no `mdmaster`.** Sem a linha, o `frog` imprime `!initialize coefficients`, ignora o `sh_coeffslog.1` herdado e volta ao estado puro (geometria e Etot ficam idênticas, então o erro não aparece nelas). Conferir: ciclo 2 do `sh_coeffs` do segmento novo não pode ser puro.
- O `frog` roda sozinho em segundos numa cópia do diretório (com `control`, `gradient`, `egradmonlog.1`, `mdlog.1`, `mdmaster`): testar mudanças de reinício assim antes de gastar job. Verificado só no `frog` isolado; segmento completo: job `367336`.
- **Arquivo `stop` também é lido pelo `egrad`** (2026-12-12, 8.0.1, SH nativo): um vigia que faz `touch stop` para encerrar o `jobex` após o salto pode pegar o `egrad` no Davidson (`job.last`: "Found stop file"; `jobex.out`: "egrad ended abnormally"). Não é falha física: aceitar quando o salto já está em `event.yaml` (1 em 10 trajetórias na bohr).
- **Logs do SH/egrad têm números colados** (`0.72249153415609D-050.000…`): parsear com expoente de exatamente 2 dígitos (`D[+-]\d\d`); com `\d+` o valor sai errado sem erro (2026-12-14).
- **Energia por passo no SH nativo:** `energy` col. 2 = SCF; col. 5 (fase S1) = excitação do estado ativo; Ecin vem das velocidades do `mdlog.1` (quadro = t, 24 coords, dt, 24 velocidades). Script: `scripts/azobenzeno/sh_bohr/analyze_sh_energy.py` (2026-12-14).

## Banners e `$soes` no TM 8.0.1 (2026-12-14, harpia, luminol-onooh T0.4)
- **`aoforce` e `escf` 8.0.1 NÃO imprimem "ended normally"** (nem em stdout nem em stderr; conferido em `1367`, `.err` de 0 byte; corrige a anotação anterior deste dia). Sucesso = `force : all done` / `escf : all done` no stdout + ausência de `ended abnormally`. `ridft` e `freeh` imprimem o banner no stderr. `"chem.pot."` aparece também no rodapé do `freeh`: validar pela linha `298.15`.
- **`$soes` do teste de estabilidade é UMA linha: `$soes all 1`** (manual L6079). A forma em duas linhas (`$soes` / ` all 1`, usada em `setup_stability_test.sh`) faz o `escf` 8.0.1 morrer com "incomprehensible line in $soes / escf ended abnormally" (vale para `triplet` em RKS e `urpa` em UKS).
- `xtb dock` (xtb 6.7.1 do `$TURBODIR`) com `--alpb water` deu SIGSEGV (forrtl 174) em luminol + ONOOH — causa ainda não diagnosticada.
- **`run_watched` em laço de tarefas curtas (2026-12-14):** o intervalo padrão de 60 s faz cada chamada durar ≥ 60 s; usar `WATCHDOG_POLL_SEC=2`.
- **Falso PASS em scan com vínculo (2026-12-14, `scanprep -c`, HONO):** `scan_energy.dat` com 3 linhas não prova nada; os 3 pontos tinham a mesma geometria (N–O 2,556 bohr) e energias iguais a 4e-7 Eh apesar de `$constraints ... start/end`. Conferir a distância em cada `stre_*/coord`. Causa não investigada.
- **r2SCAN-3c usa def2-mTZVPP** (não def2-mTZVP, que é a base do B97-3c; corrige `conformer-funnel.md` passo 3).
- **`define` GRAVE: a carga pode ser engolida (2026-12-14, TM 8.0.1).** Depois de `eht` vem "DO YOU WANT THE DEFAULT PARAMETERS FOR THE EXTENDED HUECKEL?" e só DEPOIS "ENTER THE MOLECULAR CHARGE". Enviar a carga logo após `eht` (ou `eht`, `-1`) deixa a carga em 0 e a espécie carregada sai NEUTRA, sem erro. Sequência certa: `eht`, `y` (ou vazio), carga. **Sempre conferir nº de elétrons ocupados no `control` = ΣZ − carga** (`check_electrons` em `setup_reaction_template.py`). `setup_metal_complex_template.py` e `setup_gw_bse_template.py` ainda têm a sequência antiga: conferir antes de usar com carga ≠ 0.
  - Hipótese não verificada para esse scan: `$optimize cartesian on` / `internal off` faz o vínculo em internas (`f` no `$intdef`) ser ignorado; testar com internas redundantes.

## dscf/ridft imprimem "all done" mesmo sem convergir (2026-12-15)
ROHF (`$open shells type=1`) oscilou 1500 iterações e o `dscf` ainda terminou com `dscf : all done`; o `ccsdf12` seguinte falhou com `faulty orbitals:$scfmo` (cabeçalho `$scfmo scfdump=` em vez de `scfconv=`). Validar SCF também por ausência de `did not converge|cannot be satisfied`. Camada aberta: `$scforbitalshift closedshell=1.0` + `$scfdamp start=5 step=0.05 min=0.5` (manual §6.1, l.4621) converge em minutos. `ccsdf12` aceita referência ROHF (manual l.7748).

## aoforce com $senex dá Hessiana errada (2026-12-15)
LH⁻ PBE0/def2-TZVP: RI-K e troca exata dão -233/108/140 cm⁻¹; senex dá 151/175/271. Funcionais sem RI-K (HSE06, ωB97X-D, ωB97M-V) usam senex no aoforce: não confiar nas frequências sem checar contra troca exata.

- **Estabilidade de camada aberta (UKS), 2026-12-15 (luminol-onooh, M06-2X/def2-TZVP COSMO):** o manual (§8.4.5, `$scfinstab urpa` l.6103) só documenta `urpa` como excitações a partir de referência UHF/UKS; a análise de instabilidade (`singlet|triplet|non-real`) é só de camada fechada. Gate usado para dubletos: `escf` com `$scfinstab urpa` + `$soes all 1` em cópia `stab_<tag>`; menor energia de excitação RPA > 0 ⇒ sem instabilidade real (`.stages/STABILITY_OK` guarda o valor rotulado como excitação, não autovalor de matriz de estabilidade). Quase-degenerescência Π (•OH: 0,07 eV) aparece como excitação pequena positiva, não instabilidade; `freeh` usa g_el=2 e ignora degenerescência orbital/spin-órbita (~−0,4 kcal/mol em G(•OH)). Ferramentas: `check_stab_rad.py`, `job_stab_rad.sh` (branch `luminol-onooh`).
- **`setup_metal_complex_template.py` e `setup_gw_bse_template.py` engoliam a carga** (faltava o `y` do prompt Hückel antes da carga), corrigido 2026-12-15 + guard de elétrons (`check_electrons`; pula com aviso se `$ecp` ou Z>36). Auditoria de 200 `define_session.log`: só 2 diretórios de teste (`luminol_onooh/_testes/scaling_*`) saíram com carga errada; nenhum resultado de produção afetado. **`setup_gw_bse_template.py` continua quebrado** (define preso no menu da base auxiliar jkbas, `GENERAL MENU` não alcançado; já falhava com código original e carga 0 em teste de 2 átomos; NO2⁻ também).

- **2026-12-17 · falso STALLED em scan (`scan_start.sh` sob `run_watched`, job 1483 harpia):** o watchdog só olha `find $dir -maxdepth 1`; o scan faz `cd stre_*` e escreve só nas subpastas, então 2 h depois o grupo foi morto com o ponto em ciclo 55 ainda progredindo (~2 min/ciclo). Contorno sem editar o watchdog: no `scan_start.sh`, `jobex -c 800 | tee -a jobex.out` (o stdout redirecionado do `run_watched` no diretório do scan cresce a cada ciclo). Reinício do ponto morto: `rm GEO_OPT_RUNNING not.converged STALLED`, `touch GEO_OPT_FAILED` (senão o script pula com "something is strange" ou refaz o define) — retoma da última `coord`. Proposta pendente ao usuário: `WATCHDOG_DEPTH`.
- **2026-12-16 · `coord` escrito pelo `define` pode vir com `$coord  natoms= N`** (TM 8.0.1): parser que lê "4 colunas por linha" após `$coord` quebra (`ValueError`); pular a linha com `natoms=`. No caso real isso faria a checagem pós-opt marcar 8 jobs como falhos.

## Retomada de scan relaxado após TIMEOUT/scancel (2026-12-20, harpia TM 8.0.1)
- O ponto em andamento fica com `GEO_OPT_RUNNING` e o `scan_start.sh` o PULA ("something is strange. skipping...") ao resubmeter. Antes: `rm GEO_OPT_RUNNING not.converged` + `actual -r`; sem `GEO_OPT_FAILED` o ponto refaz o `define` de internas a partir da geometria atual.
- Custo (M06-2X-D3/def2-TZVP COSMO, 8 CPU, luminol+OH, ~22 átomos): 120–185 ciclos e ~10–13 h nos pontos finais; 11 pontos sequenciais não couberam em 72 h (estimativa 90–180 núcleo-h, real >590).

## define por template: sem jbas/auxbasis e `$scfiterlimit 30` (2026-12-23, access, clusters azo-Au)
- Os `setup_*_tzvp_template.py` (`b all def2-TZVP`) gravam `$rij` sem `jbas`/`$jbas file=auxbasis` e deixam `$scfiterlimit 30`. Antes do `sbatch`: `make_rij_auxbasis.py` + `patch_camb3lyp_au_control.py` (`work_turbomole/scripts/scripts/`); o segundo também fixa 1500. Não testado se o `ridft` aceitaria o `control` sem eles.
- Au: o `define` atribui `def2-ecp` sozinho.
- Rodar o template com `/usr/bin/python3` (tem `pexpect`; o python do conda não) e o ambiente TM carregado.
- `orq submit` exige `work_turbomole/<material>/<tipo>_<base>_<funcional>`, com `tipo` sem `_` (ex.: `tddft-au2_def2-TZVP_camb3lyp`).

## Reaproveitar `control` depois de acrescentar átomos (2026-12-23, harpia, T6-aguas)
- Copiar o `control` de um TS e só trocar o `coord` (+1 H2O) não funciona: `$rundimensions natoms`, `$alpha/$beta shells` e os orbitais são do sistema antigo; `ridft` aborta ("did not provide proper UHF start orbitals") e o job sai como "fim". Mudou o número de átomos → `define` de novo. Antes do `sbatch`: conferir `natoms` = linhas do `coord` e que os arquivos `alpha`/`beta` existem.

## Acrescentar átomos a um `control` UHF pronto (2026-12-23, luminol T6-aguas, harpia 1519)
- Copiar o `control` e só acrescentar átomos ao `coord` (ex.: H2O explícita) deixa `natoms`, `$alpha/$beta shells` e MOs do sistema antigo. Sem os arquivos `alpha`/`beta`: `moget` "you did not provide proper UHF start orbitals", depois `CONTRL dead = actual step`. Com a ocupação antiga e MOs presentes, rodaria com a carga errada (aqui +10).
- Fix: `define` novo com o `coord` final (`setup_reaction_template.py --coord`, tem guarda de contagem de elétrons), trazer `alpha`/`beta`, `$alpha/$beta shells` e `natoms`; conferir Σocupação = ΣZ − carga antes do `sbatch`.
- Camada aberta: o `define` faz um prompt extra (orbitais naturais, depois de aceitar a ocupação) que engole o `dft` de um template pexpect; responder `n` (corrigido em `setup_camb3lyp_tzvp_template.py`, 2026-12-23). UKS: `$scfinstab urpa`.

## Mínimo com imaginária mole (< ~30i cm⁻¹): limiar padrão converge na encosta (2026-12-25, luminol-onooh, a validar)
- `GEO_OPT_CONVERGED` com thrmaxgrad 5e-4 e 1 imaginária −17 cm⁻¹ (•OH em complexo LH2+•OH+H2O); deslocar 0,2 bohr e reotimizar parou em 7 ciclos com o mesmo modo (ΔE −3e-6 Eh, grad máx 3e-5).
- Tentativa (job harpia 1536, resultado pendente): deslocamento 0,8 bohr, `$statpt thrmaxgrad 1.0d-5 thrrmsgrad 5.0d-6`, `jobex -gcart 5`, `$scfconv 8`, `$forceinit on carthess` com a `$hessian` do aoforce; grid inalterado.
