# Orquestrador: avisos push só para problemas + sessão por aviso + debug autônomo (design, 2026-12-15)

Aprovado pelo usuário em conversa (2026-12-15). Substitui o relé `orq-rc` com `/loop`.

## Por quê
- `orq-rc` em `/loop 5m` acumulava contexto → custo crescente. Já mitigado (commit "orq-rc sem /loop, reinício 12h"): sessão ociosa, acordada por `tmux send-keys DRENAR`.
- O usuário só quer push quando houver problema que ele precisa resolver; ao tocar no push, quer cair numa sessão nova com o contexto daquele aviso.
- Fim normal de job/plano e rotina vão para o relatório diário (10h), de onde ele segue para a escrita do paper.

## Classificação dos avisos
**Push + sessão nova** (`--urgente`):
- etapa com `decisao_usuario` à frente (`prompts/evento.md:7`, parte "próxima tem decisao_usuario");
- falha que o orquestrador não resolveu; ajuste de plano que mude ciência/custo (ver limite);
- conflito git/rebase em curso no cofre, `run_claude` falhando, `orq doctor` com problema (`run_claude.sh:23,26,72`, `ronda.md:3`);
- `inacessivel` SEMPRE (não só 2ª vez em 24 h; `evento.md:13`);
- "relatório pronto" (`relatorio.md:11`), com o caminho do arquivo.

**Só relatório** (não-urgente → `avisos.log`, nunca push):
- fim normal com etapa encadeada; plano encerrado (seção "Pronto para escrita do paper"; hoje `evento.md:7` avisa urgente: separar os dois casos);
- ronda, "submetida" (`montagem.md:9`), lock ocupado (`run_claude.sh:18`);
- cada debug automático, em seção "Debug (estudo)": erro, evidência, diagnóstico, correção, resultado.

## Debug autônomo (derruba o aval do usuário nos planos de debug)
- Livre, sem perguntar: correção técnica no MESMO nível de teoria (mixing/damping, restart, walltime, memória, resubmeter após travamento, trocar de cluster por motivo técnico) com custo ≤ 1,5× o planejado.
- Continua indo ao usuário (push): muda funcional, base, cutoff, malha k, material; custo > 1,5×; etapa com `decisao_usuario`.
- `saude erro` (DIR_INEXISTENTE etc.): registro/caminho, sem cancelar; vai só para "Debug (estudo)".
- Regras duras NÃO mudam: `gate.py` e `~/.claude/CLAUDE.md` (coaraci nó inteiro, e-mail, `run_watched`, pastas).
- Muda: `prompts/comum.md` (regra 1 e definição de "Ajuste no plano"), `evento.md:10-12`, `montagem.md:5`, `relatorio.md`.

## Sessão por aviso (urgente)
`notificar.py enviar --urgente` → sobe `tmux -L orq new-session -s orq-av-<id>` com `claude --remote-control "orq: <resumo>" --model haiku` em `~/cofre`, sem `CLAUDE_CODE_OAUTH_TOKEN`; prompt inicial: aviso + dados (cluster, jobid, projeto, caminho do log), chamar `PushNotification`, esperar o usuário. Permissões iniciais só leitura (`orq status/ler`, `squeue/sacct`, leitura do cofre); ações só quando o usuário pedir, sempre via `orq submit|cancel` (gate). Encerra após 12 h sem mensagem. Sem limite de sessões nem reaproveitamento por job (volume baixo). Falha ao subir → e-mail da access (plano B atual).

## Não-urgente
`notificar.py enviar` sem `--urgente` → grava em `avisos.log` (estado do orquestrador); `relatorio.md` lê e consolida. Prompts continuam chamando do mesmo jeito.

## Spike (bloqueia a sessão por aviso)
Confirmar com uma sessão descartável: (a) `PushNotification` funciona logo na partida de `claude --remote-control` criada por tmux; (b) tocar no push abre a sessão que o enviou; (c) várias sessões RC simultâneas na mesma conta; (d) sem `CLAUDE_CODE_OAUTH_TOKEN` o login claude.ai basta. Até passar: manter o relé `orq-rc` (DRENAR) como está. Se (b) falhar, o desenho cai para: relé único + sessão sob demanda pelo usuário.

## Fora de escopo
Responder push por outro canal; mudar o gate duro; reescrever monitor.py.

## Resultado do spike (2026-12-15) e status
PC (spike1–3) e access (spike4): (a) push chega ao celular (texto "Not sent... active in this terminal" nas sessões recém-criadas não é confiável; ocioso diz "sent"); (b) tocar abre a sessão certa (confirmado pelo usuário em spike1/2); (c) várias sessões + `orq-rc` coexistem; (d) sem token sobe logada; (e) sobrevive à unidade criadora e ao restart do `orq-rc.service`; (e2) matar o servidor de uma não derruba outra (o processo `claude` fica em scope `tmux-spawn-*`, não na unidade); (f) sem diálogo bloqueante; (g) `session_activity` não avança com atividade do app → vida efetiva 12 h desde a criação; (h) `orq status` roda dentro da sessão (PC e access). **Decisão: 4A** (sessão por aviso é o padrão; modo `rele` mantido como reserva comutável). Status: implementado.
