# Regras globais (Roberto)
Texto integral: `~/skills/global/regras-detalhe.md`.

## Skills e modelos
- `git -C ~/skills pull` no início; no fim `status` e, se mudou, commit+push. Conflito: linha a linha, nunca --theirs/--ours.
- Faltou método → skill do código (turbomole|vasp|cp2k-pipeline) antes de adivinhar. TURBOMOLE novo: `grep -n -i` no manual `references/Turbomole_Manual_8-0.md`, nunca ler inteiro.
- Claude Code: Sonnet principal, advisor Opus (antes de fechar plano, ao travar, antes de concluir). Plano e revisão (plano/código): subagente `opus-planner`. Tarefa pequena: `haiku-tarefas`, conferir o retorno.

## Cofre (`~/cofre`)
- Início: `git -C ~/cofre pull && python3 ~/cofre/tools/cofre.py start [proj]`; nunca ler estado, `_log/`, handoff ou archive inteiros. Fim/marco: skill `cofre-sync`, regras em `PROTOCOL.md`.
- A fazer → `- [ ] (user|ia) texto — AAAA-MM-DD` em `## Pendente` da nota, nunca só na conversa.
- Precedência: pedido > CLAUDE.md > skill > nota > memória local. Fato de projeto vai para o cofre, um lugar só.

## Jobs de cluster (regras duras; texto integral e conferências em `regras-detalhe.md`)
- coaraci: nó inteiro, 48 núcleos pedidos e USADOS (`par48-x`, `-N 1 --exclusive --mem=0`; exceção `gpu-x`).
- E-mail em todo job (SLURM `--mail-type=ALL`; PBS `-M` e `-m abe`). Todo programa via `run_watched` (`global/job_watchdog.sh`).
- Só `orq submit`/`orq cancel`; custo antes só se o cálculo ainda não foi aprovado (aprovado → submete direto), depois encerrar a vez; nunca polling. Cluster novo: `~/cofre/02_Memory/meta/novo-cluster.md`.

## Textos
- .tex/relatórios só no PC (`~/Documentos/research/<Projeto>/…`), nunca no cluster; estrutura em `~/cofre/02_Memory/meta/estrutura-textos.md`.
