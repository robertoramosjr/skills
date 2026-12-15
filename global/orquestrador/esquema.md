# Esquemas do orquestrador (fonte: registro.py)

## `~/cofre/00_State/jobs.json` — `{"versao":1,"jobs":[Job]}`
Job: `jobid` · `cluster` (harpia|access|picasso|coaraci|bohr) · `projeto` · `codigo` (vasp|turbomole|cp2k|crystal|lobster|multiwfn) · `etapa` (id no plano) · `dir` (no cluster) · `saida` (arquivo principal de saída) · `vigiar` (null|metodo_novo|material_novo) · `estado` (fila|rodando|fim|falha|cancelado|desconhecido) · `submetido`/`atualizado` (ISO).
Opcionais: `o_que`, `ao_terminar` (texto da vista running_jobs).
- Array: registrar o id base (`1427`); o estado agrega `1427_N`.
- Escrever **só** via `orq` (submit/cancel) ou monitor; nunca editar à mão com job rodando.

## Plano `~/cofre/02_Memory/<codigo>/_plano/<material>.json`
`projeto` · `codigo` · `cluster` · `vigiar` · `etapa_atual` · `etapas: [Etapa]`.
Etapa: `id` · `descricao` · `dir` · `criterio_ok: [{"arquivo": rel. ao dir, "contem"|"nao_contem": texto}]` · `proxima` (id|null) · `decisao_usuario` (bool: true para a cadeia e vai para `decisoes.md`) · `o_que_levanta` (para o relatório).
- Validação de fim **por texto** (`remote_check.py criterio`), nunca por COMPLETED.

## Eventos pendentes `~/cofre/00_State/orq_eventos.jsonl` (compartilhado; `orq eventos --consumir` remove a linha)
`{"id": "<cluster>:<jobid>:<tipo>:<estado>", "ts", "tipo": fim|falha|saude|desconhecido|inacessivel, "cluster", "jobid", "projeto", "detalhe"}`. Consumir com `orq eventos --consumir ID...`.

## Hub duplo
PC seg–sex 08:30–17:00, access fora; quem age: `orq lider` (concessão em `~/.local/state/orquestrador/lease.json` NA access). Ações: `~/cofre/04_Archive/orq/acoes-AAAA-MM.log`.

## Push (Task 7, spike 2026-12-15 → caminho B)
- `claude -p` não envia push: "Mobile push not sent (Remote Control inactive)".
- `notificar.py enviar "txt" [--urgente]` → `push.queue` (+ e-mail pela access se urgente ou orq-rc parado).
- Sessão residente `orq-rc` (`tmux -L orq` + `claude --remote-control orquestrador-<hub>`; no PC unidade `orq-rc.service` Type=forking `Restart=on-failure`, reinício a cada 12 h, `rc.reinicio`) SEM `/loop` (token só quando há aviso): `notificar.py enviar` enfileira e cutuca por `tmux send-keys DRENAR` → `notificar.py drenar` → PushNotification por linha. Fallback: o monitor (20 min) recutuca se `push.queue` ficar >10 min parada. Também é o canal de conversa do usuário pelo app.

## Modelos por fase (decisão do usuário, 2026-12-15)
- **Fase 1 — verificação, ronda, evento, relatório: Haiku.** Lê saídas, fecha `desconhecido`, registra, relata, avisa. Bloqueados: `orq submit|cancel|put|mover|novo` e edição em `~/skills`. O que exige ação vira `orq montar <projeto> <codigo> "tarefa" [--cancelar c:jobid]` → `00_State/orq_montagem.jsonl`.
- **Fase 2 — montagem de inputs, correção, submit/cancel: Sonnet com advisor Opus** (`--settings '{"advisorModel":"opus"}'`; advisor antes de cada submit/cancel). Roda no mesmo `run_claude.sh`, logo após a fase 1, só se houver montagem pendente (sobras de rodada anterior incluídas).

## Armadilhas (verificadas no go-live, 2026-12-15)
- `claude -p`: escopo de escrita é `Edit(//abs/**)` (cobre Write); `Write(...)` no allow não tem efeito. Com `--setting-sources project,local` a ferramenta Skill não vê `~/.claude/skills` → prompt manda ler `SKILL.md` com Read. Advisor no headless: `--settings '{"advisorModel":"opus"}'` funciona.
- `sacct -s <estados>` junto com `-S` devolve vazio (harpia/picasso): filtrar estado no Python. `$(qstat | awk)` tem o rc do awk: separar a captura.
- Sessão `orq-rc` não pode herdar `CLAUDE_CODE_OAUTH_TOKEN` (Remote Control exige login claude.ai). 1ª execução pede confiança na pasta (`~/cofre`) e, no PC, o diálogo do Chrome.
- bohr sem chave GitHub: `~/skills` só atualiza por HTTPS (`orq.PULL_SKILLS`). access: `/usr/bin/python3` é 3.6 → `ORQ_PATH_EXTRA` com o 3.12 do grid.
- `instalar.sh` sem crontab prévio + `set -e`: `grep -v` vazio abortava; bit +x tem de estar no git (senão o repo fica sujo e o headless não faz pull).
