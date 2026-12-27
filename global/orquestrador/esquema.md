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

## Avisos (design `docs/2026-12-15-avisos-design.md`, implementado 2026-12-15)
- Todo aviso vai ao log JSONL `~/cofre/04_Archive/orq/avisos-AAAA-MM.jsonl` (compartilhado pelos 2 hubs via `orq sincronizar`; `.gitattributes` com `merge=union`). Campos: `ts, hub, tipo, urgente, texto(≤2000), projeto, cluster, jobid, arquivo`. `tipo` ∈ rotina|submetida|debug|paper|problema|relatorio. Ler: `notificar.py avisos --horas 24` (o relatório das 10h consolida).
- `notificar.py enviar "txt" [--urgente] [--tipo T] [--projeto --cluster --jobid --arquivo]`. SEM `--urgente` → só log (nunca push). `--urgente` (decisão do usuário, ajuste no plano, falha não resolvida, conflito git, `orq doctor` ruim, `inacessivel`, relatório pronto) → sessão nova `orq-av-AAAAMMDD-HHMMSS-xxxx`.
- Sessão `orq-av-*`: um servidor tmux por sessão (`tmux -L <nome>`); no PC nasce por `systemd-run --user --unit <nome>` com `--setenv` (PATH, ORQ_*), na access por `setsid` com `env`. `claude --remote-control "orq: <resumo>" --model haiku` em `~/cofre`, sem `CLAUDE_CODE_OAUTH_TOKEN`; prompt em `prompts/aviso.md`; permissões só de leitura + `PushNotification` (`ALLOW_AV`); ação em job só a pedido do usuário via `orq submit|cancel`. Falha ao subir → e-mail da access.
- Ceifador (`notificar.py varrer`, chamado pelo monitor a cada 20 min): mata `orq-av-*` com > 12 h e apaga socket órfão. **Limite:** `session_activity` do tmux só avança com entrada no terminal, não com mensagens do app; na prática a vida é 12 h desde a criação.
- `ORQ_AVISO_URGENTE=sessao` (padrão) | `rele` (reserva: fila `push.queue` + sessão `orq-rc` acordada por `tmux send-keys DRENAR`; `cron.sh rc` sobe à mão; o serviço `orq-rc` não é mais habilitado).
- Resultado do spike (2026-12-15): sessão criada por tmux/`systemd-run` (PC) e `setsid` (access) sobe logada sem o token e sem diálogo; push chegou ao celular e abriu a sessão certa; várias sessões coexistem; `orq status` roda dentro delas; matar o servidor de uma não derruba outra; restart do `orq-rc.service` não derruba `orq-av-*`. Armadilha: com a TUI "ativa" (prompt inicial recém-passado) a ferramenta responde "Not sent because you're active in this terminal" mas o push chegou; com terminal ocioso diz "Terminal and mobile notification sent". O `aviso.md` manda tentar de novo após `sleep 60`.

## Decisões do usuário (2026-12-27, `decisoes.py`)
`orq decisoes <projeto>` lista decididas (7 dias) e abertas; `orq decidir <projeto> "<frase>" --fecha TRECHO...` fecha os itens do assunto, grava `DECIDIDO <data>` e sincroniza. `notificar.py enviar --urgente --projeto P` com aviso urgente ou decisão de P há ≤ 3 dias → exit 4, vai só ao log e imprime o histórico; assunto diferente passa com `--assunto-novo "<motivo>"`. Sem `--projeto` (relatório, git, doctor) não há trava. Origem: validação do AL9 pedida 3× porque a resposta não foi gravada. Testes: `tests/test_decisoes.py`.

## Modelos por fase (decisão do usuário, 2026-12-15; debug autônomo sem aval, mesma data)
- **Fase 1 — verificação, ronda, evento, relatório: Haiku.** Lê saídas, fecha `desconhecido`, registra, relata, avisa. Bloqueados: `orq submit|cancel|put|mover|novo` e edição em `~/skills`. O que exige ação vira `orq montar <projeto> <codigo> "tarefa" [--cancelar c:jobid]` → `00_State/orq_montagem.jsonl`.
- **Debug autônomo:** correção técnica no mesmo nível de teoria e custo ≤ 1,5× segue sem aval do usuário e vira item em "Debug (estudo)" do relatório; funcional/base/cutoff/malha k/material, custo > 1,5× ou `decisao_usuario` vão ao usuário (push). Regras duras (`gate.py`) intocadas.
- **Fase 2 — montagem de inputs, correção, submit/cancel: Sonnet com advisor Opus** (`--settings '{"advisorModel":"opus"}'`; advisor antes de cada submit/cancel). Roda no mesmo `run_claude.sh`, logo após a fase 1, só se houver montagem pendente (sobras de rodada anterior incluídas).

## Armadilhas (verificadas no go-live, 2026-12-15)
- `claude -p`: escopo de escrita é `Edit(//abs/**)` (cobre Write); `Write(...)` no allow não tem efeito. Com `--setting-sources project,local` a ferramenta Skill não vê `~/.claude/skills` → prompt manda ler `SKILL.md` com Read. Advisor no headless: `--settings '{"advisorModel":"opus"}'` funciona.
- `sacct -s <estados>` junto com `-S` devolve vazio (harpia/picasso): filtrar estado no Python. `$(qstat | awk)` tem o rc do awk: separar a captura.
- Sessão `orq-rc` não pode herdar `CLAUDE_CODE_OAUTH_TOKEN` (Remote Control exige login claude.ai). 1ª execução pede confiança na pasta (`~/cofre`) e, no PC, o diálogo do Chrome.
- bohr sem chave GitHub: `~/skills` só atualiza por HTTPS (`orq.PULL_SKILLS`). access: `/usr/bin/python3` é 3.6 → `ORQ_PATH_EXTRA` com o 3.12 do grid.
- `instalar.sh` sem crontab prévio + `set -e`: `grep -v` vazio abortava; bit +x tem de estar no git (senão o repo fica sujo e o headless não faz pull).

## Submissões condicionais `~/cofre/00_State/orq_submissoes.json` (2026-12-18, `submissoes.py`)
`{"versao":1,"itens":[{id, cluster, fila, limite, projeto, codigo, etapa, dir, script, saida, vigiar, recusou_com, erro}]}`.
O tick do monitor (20 min, sem LLM, hub líder) conta os jobs do usuário na `fila` (`qstat -u`) e, havendo vaga, roda `orq submit` (gate intacto), item a item, na ordem. Submetido sai da fila; com a fila vazia o arquivo é apagado (mecanismo inerte). Recusa do qsub por limite de grupo grava `recusou_com` (só retenta com contagem menor); recusa do gate/pós-check marca `erro`, avisa urgente e NÃO prende o item seguinte. Testes: `tests/test_submissoes.py`.
