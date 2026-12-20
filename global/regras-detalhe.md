# Regras globais — versão completa (movido de CLAUDE.md em 2026-12-17)

Lido por Claude e Gemini. O `CLAUDE.md` global traz só o resumo; aqui está o texto integral das regras, com incidentes e comandos de conferência. Em conflito, vale este arquivo.

## Skills (`~/skills`)
- Início: `git -C ~/skills pull`. Fim: `git -C ~/skills status`; mudou → add/commit/push. Conflito: linha a linha, nunca `--theirs/--ours`.
- Faltou método, parâmetro ou armadilha → skill do código (`turbomole-pipeline`, `vasp-pipeline`, `cp2k-pipeline`) antes de adivinhar.
- Problema novo em TURBOMOLE: `grep -n -i` no manual `~/skills/turbomole-pipeline/references/Turbomole_Manual_8-0.md` (nunca ler inteiro) antes de testar no cluster; citar no plano o §/linha.

## Modelos (só Claude Code; pedido do usuário, 2026-12-10)
- Principal: Sonnet. Advisor: Opus (`advisorModel`); consultar antes de fechar abordagem/plano, quando travar e antes de declarar concluído.
- `superpowers:writing-plans`, revisão de plano e revisão de código: SEMPRE no subagente `opus-planner`, passando no pedido todo o contexto (objetivo, decisões, caminhos, restrições). `brainstorming` e `systematic-debugging` ficam na conversa principal, com consulta ao advisor.
- Tarefa pequena, simples e bem definida: delegar ao `haiku-tarefas`, sem pedir autorização. Conferir o retorno antes de usar em decisão.

## Cofre (`~/cofre`): estado, pendências, jobs
- Início: `git -C ~/cofre pull && python3 ~/cofre/tools/cofre.py start`. Projeto indicado → `cofre.py start <proj>` e só isso; nunca ler estado, `_log/`, handoff ou archive inteiros.
- Coisa a fazer → `- [ ] (user|ia) texto — AAAA-MM-DD` em `## Pendente` da nota; nunca só na conversa.
- Fim, marco, "atualiza o cofre": skill `cofre-sync`. Regras de escrita: `~/cofre/PROTOCOL.md`.
- **COARACI = NÓ INTEIRO, SEMPRE, E USADO DE VERDADE (regra dura):** TODOS os jobs da coaraci precisam REQUERER **e UTILIZAR** todos os núcleos do node; núcleos requisitados e ociosos = falha (requerer 48 e usar 16 não vale). Antes de submeter: o programa/etapa escala em 48 threads/ranks? Se não (ex.: LOBSTER na etapa COHP/ICOHP, ~16/48 em uso, job 1931989, 2026-11-10), dividir o trabalho para ocupar o nó (várias execuções/estruturas em paralelo, `&`+`wait`, ou ntasks×threads=48 com ranks reais). Após ~10 min rodando, conferir `ssh <nó> top -b -n2 -u roarj` (%CPU ≈ 4800); se ficar bem abaixo, corrigir e resubmeter, não esperar. Todo `sbatch` na coaraci leva `--partition=par48-x` (ou a da GPU), `-N 1 --exclusive --mem=0` e 48 núcleos (`--cpus-per-task=48` ou ntasks×threads=48). NUNCA 16/24/8. **Exceção `gpu-x` (compartilhada, usuário 2026-11-09): job array permitido; SEM `--exclusive`, `--gres=gpu:1 --cpus-per-task=16 --mem=32G`; detalhes em `~/cofre/02_Memory/turbomole/coaraci-install.md`.** Conferir `#SBATCH` com `grep` antes de submeter e `scontrol show job` (NumCPUs=48) depois. Falha em 2026-10-24 (job 1878811, 16 cpus).
- **E-MAIL EM TODO JOB (regra dura):** SLURM `--mail-user=<e-mail> --mail-type=ALL`; PBS (Bohr) as DUAS linhas `#PBS -M <e-mail>` e `#PBS -m abe` (sem `-M` o aviso não chega ao Gmail; falha: `367330`, 2026-12-12). Endereço na regra E-MAIL de `~/cofre/CLAUDE.md`. Conferir com `grep -E "mail|^#PBS -[Mm]"` antes de submeter e `qstat -f <id> | grep Mail_` (ou `scontrol show job`) depois.
- **WATCHDOG DE TRAVAMENTO EM TODO JOB (regra dura, 2026-11-12):** todo job de cluster (VASP/TURBOMOLE/CP2K/LOBSTER/qualquer) chama o programa por `source ~/skills/global/job_watchdog.sh; run_watched <cmd> > saida 2>&1; rc=$?` (rc 124 = travou, mata, marca FAILED e segue). Conferir com `grep run_watched` antes do `sbatch`. Falha: 1931613/1931621 travados 55 h/31 h até o TIMEOUT (~7 mil núcleo-h).
- Cluster: executar até o submit (custo antes **só se ainda não aprovado**; aprovado → submete direto) **via `orq submit`** (gate das regras duras + registro em `00_State/jobs.json`; cancelar só com `orq cancel`), encerrar a vez; nunca polling: o orquestrador (`~/skills/global/orquestrador`, hub duplo PC seg–sex 08:30–17:00 / access fora) monitora, avisa e encadeia. Na volta: reler o plano, validar por texto.
  - **Limite de jobs do grupo (bohr/PBS, 2026-12-18):** se o qsub recusar ("Maximum number of jobs for group … already in queue"), `orq submit` enfileira sozinho em `00_State/orq_submissoes.json` (rc 3, "ENFILEIRADO") e o tick de 20 min do monitor (`submissoes.py`) submete, na ordem, quando houver vaga, e se extingue ao esvaziar. Não é falha: não perguntar, não pedir ao usuário, não montar à mão, não reenfileirar via `orq montar`, não avisar como problema. Só registrar na nota "enfileirado, entra sozinho" (cofre-sync). Fila só da conta/grupo; recusa do gate continua sendo recusa.
- Cluster sem `~/.config/dracula`, sem agente SSH ou com git < 1.8.5 → completar `~/cofre/02_Memory/meta/novo-cluster.md` sem pedir.
- Precedência: pedido atual > CLAUDE.md > skill > nota do cofre > memória local do Claude. Fato de projeto vai para o cofre (o Gemini e as outras máquinas não veem a memória local).
- Um fato em um lugar só; `running_jobs` é memória (conferir `squeue`/`sacct`).

## Textos (relatórios, papers, .tex)
- Criar/atualizar SEMPRE no PC local: `~/Documentos/research/<Projeto>/<relatorio|paper_x|mini_relatorio>/` com a estrutura de `~/cofre/02_Memory/meta/estrutura-textos.md` (principal `_vX.Y.Z.tex`, `Files/`, `Figures/data/`, `bibliography/`, `old/`). Nunca editar .tex no cluster; dados vêm para `Figures/data/`.
