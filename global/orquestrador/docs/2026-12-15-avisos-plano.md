# Avisos push só para problemas: plano de implementação

> **Para agentes:** SUB-SKILL OBRIGATÓRIA: superpowers:subagent-driven-development (recomendada) ou superpowers:executing-plans, tarefa por tarefa. Passos com checkbox (`- [ ]`).

**Objetivo:** só o que o Roberto precisa resolver vira push, e cada push abre uma sessão nova `orq-av-<id>`. O resto vai para um log que o relatório das 10h consolida. Debug dentro do limite roda sem aval do usuário.

**Arquitetura:** `notificar.py enviar` passa a gravar todo aviso em `~/cofre/04_Archive/orq/avisos-AAAA-MM.jsonl` (compartilhado pelos hubs via `orq sincronizar`). O canal urgente é comutável por `ORQ_AVISO_URGENTE`:
- `rele` (padrão até o spike passar): fila + `cutucar` + e-mail, como hoje;
- `sessao`: abre uma sessão tmux própria com `claude --remote-control`; e-mail só se a abertura falhar.

Os prompts passam a classificar os avisos e o relatório lê o log por janela de 24 h.

**Stack:** Python 3 (stdlib; a access roda 3.12 do grid), bash, tmux, systemd `--user` (PC), cron (access), `unittest` (`python3 -m unittest discover -s tests`, sem pytest).

**Spec:** `~/skills/global/orquestrador/docs/2026-12-15-avisos-design.md`.

## Restrições globais
- Regras duras intocadas: `gate.py` e `~/.claude/CLAUDE.md` (coaraci nó inteiro, e-mail, `run_watched`, pastas). Nenhum teste de `test_gate.py` muda.
- Nada de `sbatch`, de cluster ou de `orq submit|cancel` real. Toda verificação usa `ORQ_DRY=1`.
- TDD em todo código. Commits pequenos em `~/skills`, com mensagem `orquestrador: ...` e rodapé `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`, seguidos de `git -C ~/skills push`.
- O relé `orq-rc` (DRENAR, reinício 12 h, recutucar >10 min) fica INTACTO até a Tarefa 4. As Tarefas 2 e 3 não podem quebrá-lo.
- **Deploy:** o orquestrador roda da cópia de trabalho `~/skills/global/orquestrador`, e o `run_claude.sh:33-37` puxa a `main` a cada rodada. Por isso as Tarefas 2–5 são feitas num worktree/branch `avisos` (`superpowers:using-git-worktrees`), com commits pequenos lá. **Nada vai para a `main` entre a Tarefa 2 e a 3.** Com só a 2 na `main`, os prompts antigos mandariam "relatório pronto" e `inacessivel` como não-urgentes, e eles iriam para um log que ninguém lê ainda. Merge + push na `main` das Tarefas 2+3 juntas, ao fim da Tarefa 3, depois da suíte verde. A Tarefa 4 é um 2º merge. A 5 é o 3º.
- Pendências novas vão em `~/cofre/02_Memory/meta/orquestrador.md` `## Pendente`, no formato `- [ ] (user|ia) texto — AAAA-MM-DD`.
- Classificação (design §Classificação). Push = `decisao_usuario` à frente; falha não resolvida; ajuste que muda ciência ou custo; conflito git; `run_claude` falhando; `orq doctor` com problema; `inacessivel` SEMPRE; "relatório pronto". Só log = fim normal encadeado, plano encerrado, ronda, submetida, lock ocupado, cada debug automático.
- Limite do debug autônomo, copiado do design:
  - Livre: correção técnica no MESMO nível de teoria (mixing/damping, restart, walltime, memória, resubmeter após travamento, trocar de cluster por motivo técnico), com custo ≤ 1,5× o planejado.
  - Vai ao usuário: mudança de funcional, base, cutoff, malha k ou material; custo > 1,5×; etapa com `decisao_usuario`.

## Desvios do design (decididos aqui; confirmar com o usuário)
1. **Onde fica o log.** O design diz "`avisos.log` (estado do orquestrador)". Este plano grava em `~/cofre/04_Archive/orq/avisos-AAAA-MM.jsonl`. Motivo: o estado local é de cada hub, o relatório das 10h roda no PC em dia útil e na access no fim de semana, e um log local perderia os avisos do outro hub. A pasta `04_Archive/orq` já entra no `orq sincronizar` (`orq.py:154`). O log é append-only, nunca truncado; o relatório filtra as últimas 24 h.
2. **Um servidor tmux por aviso.** Cada sessão usa o próprio socket, `tmux -L <nome>` (`<nome>` = `orq-av-...`). Um socket compartilhado faria o servidor nascer na unidade da 1ª sessão e prender todas as seguintes ao cgroup dela. Com socket próprio, o restart do `orq-rc.service` e o fim de outra sessão não derrubam esta. No PC, cada sessão nasce por `systemd-run --user --unit <nome>` (fora do cgroup do `orq-evento.service`, que mata tudo ao sair) com `--setenv` de `PATH`, `ORQ_COFRE`, `ORQ_STATE`, `ORQ_HUB` e `ORQ_PATH_EXTRA`. O `systemd-run` não herda o ambiente, e sem isso o `orq` some do PATH. Na access, nasce por `setsid` com `env PATH=... ORQ_...=...` dentro do comando.
3. **E-mail nos urgentes.** No modo `sessao` só sai se a sessão não subir. No modo `rele` continua como hoje.

## Pontos de atenção na revisão (cada um tem teste na tarefa dona)
1. O id do aviso vira nome de sessão tmux. `:` e `.` são proibidos, e o id de evento `<cluster>:<jobid>:...` tem `:`. O nome é `orq-av-AAAAMMDD-HHMMSS-<4 hex>` (Tarefa 2, `test_nome_sessao_sem_dois_pontos`).
2. Texto com `'`, `"`, `$`, `` ` `` ou quebra de linha dentro do prompt e do nome `--remote-control` chega intacto, sem injeção de shell (Tarefa 2, `test_aspas_e_cifrao_no_prompt`).
3. O argv da sessão tem `env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDECODE`. O `run_claude.sh` carrega o env com o token, e o Remote Control exige o login claude.ai (Tarefa 2, `test_sessao_sem_token`).
4. `ORQ_DRY=1` não cria sessão, não manda e-mail, não cutuca e não toca em `push.queue` (Tarefa 2, `test_dry_urgente_sessao`).
5. O ceifador mata só servidores `orq-av-*` ociosos há > 12 h, nunca `orq-rc` nem uma `orq-av` ativa. Socket órfão (sem servidor) é apagado (Tarefa 2, `test_varrer_so_orq_av_ociosa`, `test_varrer_socket_orfao`).
6. O `orq` dentro da sessão está no PATH e enxerga o cofre certo (Tarefa 2, `test_sessao_pc_setenv`; spike (h)).

---

### Tarefa 1: spike descartável (bloqueia o modo `sessao`)

Sem código no repo. O script fica em `/tmp/claude-1000/s/410450058477/scratchpad/spike-av.sh` ou numa pasta temporária, nunca no git. O resultado vai para uma seção nova "Resultado do spike (AAAA-MM-DD)" no fim do design.

**Files:**
- Modify: `docs/2026-12-15-avisos-design.md` (anexar o resultado)
- Modify: `~/cofre/02_Memory/meta/orquestrador.md` (`## Pendente`)

- [ ] **Passo 1: pendência do usuário.** Adicionar `- [ ] (user) spike de avisos: tocar no push "spike 1" e "spike 2" e dizer se cada um abriu a sessão certa — 2026-12-15`. O critério (b) exige o celular do Roberto; o agente não o verifica sozinho.
- [ ] **Passo 2: subir 2 sessões no PC, como o modo `sessao` fará.** Fazer a chamada de dentro de uma unidade transitória, para imitar o `orq-evento.service`: `systemd-run --user --wait --collect bash -c '<cmd>'`, onde `<cmd>` é:
  ```bash
  systemd-run --user --collect --unit orq-av-spike1 -p Type=forking \
    --setenv=PATH="$HOME/skills/global/orquestrador/bin:$PATH" \
    tmux -L orq-av-spike1 new-session -d -s orq-av-spike1 -x 200 -y 50 -c "$HOME/cofre" \
    "env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDECODE claude --remote-control 'orq: spike 1' --model haiku --allowedTools PushNotification -- 'Envie PushNotification com o texto: spike 1, toque aqui. Depois espere.'"
  ```
  Repetir com `spike2`, com o `orq-rc` vivo.
- [ ] **Passo 3: conferir e anotar passa/falha.**
  - (a) Push "spike 1" chega ao celular em ≤ 2 min. Conferir também `tmux -L orq-av-spike1 capture-pane -p -t orq-av-spike1` sem erro de "Remote Control inactive".
  - (b) Tocar no push abre ESSA sessão no app (responde quem é). Passo do usuário.
  - (c) spike1, spike2 e `orq-rc` aparecem e respondem ao mesmo tempo no app.
  - (d) Sem `CLAUDE_CODE_OAUTH_TOKEN` a sessão sobe logada; o pane não pede `/login`.
  - (e) A sessão sobrevive ao fim da unidade que a criou (`systemctl --user list-units 'orq-av-*'` + `tmux -L orq-av-spike1 ls`) e a `systemctl --user restart orq-rc.service`.
  - (e2) `tmux -L orq-av-spike1 kill-server` deixa a spike2 viva, e `cat /proc/<pid do claude da spike2>/cgroup` mostra `orq-av-spike2.service`.
  - (h) No app, pedir à spike1 "rode `orq status`": ela roda (o `orq` está no PATH) e lista os jobs do cofre real.
  - (f) A sessão sobe sem diálogo bloqueante, nem de confiança de pasta nem do Chrome no PC: o pane mostra o prompt já processado.
  - (g) `tmux -L orq-av-spike1 ls -F '#{session_name} #{session_activity}'` com a TUI ociosa por 15 min: `session_activity` não avança. Se avançar, o ceifador usa `#{session_created}` como teto (Tarefa 2, constante `CAMPO_IDADE`).
- [ ] **Passo 4: repetir (a), (d), (f) e (g) na access** com `setsid tmux -L orq-av-spike3 new-session -d ... "env PATH=... claude ..."`, sem `systemd-run`, mais (h), a partir de `ssh access`.
- [ ] **Passo 5: limpar.** `tmux -L orq-av-spikeN kill-server` para cada spike, nos dois hubs.
- [ ] **Passo 6: registrar a decisão no design e commitar** (`orquestrador: resultado do spike de avisos`).
  - (a), (b), (c), (d), (e), (e2) e (h) passam → Tarefa 4 com `ORQ_AVISO_URGENTE=sessao`.
  - (f) falha → pré-aceitar a confiança em `~/cofre` (`claude` interativo uma vez em cada hub) e refazer.
  - (g) falha → `CAMPO_IDADE = "session_created"`.
  - **(b) falha → plano B do design:** relé único + sessão sob demanda. `ORQ_AVISO_URGENTE` fica `rele`, a Tarefa 4 é só a parte "B" e o resto do plano vale igual.
  - (a), (c) ou (d) falham → idem plano B.
  - (e), (e2) ou (h) falham → corrigir a montagem do comando (unidade, `--setenv`) e refazer; não é motivo para o plano B.

### Tarefa 2: `notificar.py`, log de avisos e sessão por aviso (TDD)

**Files:**
- Modify: `notificar.py`
- Create: `prompts/aviso.md` (prompt inicial da sessão `orq-av`)
- Modify: `orq.py:152-155` (nada: `04_Archive/orq` já está no `alvo`; só conferir com teste)
- Modify: `run_claude.sh:14,18` (o `avisa` aceita `--tipo`)
- Modify: `cron.sh` ramo `monitor` (chamar `notificar.py varrer`)
- Modify: `~/cofre/.gitattributes` (criar com `04_Archive/orq/*.jsonl merge=union` e `04_Archive/orq/*.log merge=union`)
- Test: `tests/test_notificar.py`

**Interfaces (produz):**
- `TIPOS = ("rotina", "submetida", "debug", "paper", "problema", "relatorio")`
- `PREFIXO = "orq-av-"`, `MAX_LOG = 2000`, `CAMPO_IDADE = "session_activity"`, `OCIOSA_H = 12`
- `MODO = os.environ.get("ORQ_AVISO_URGENTE", "rele")`, lido a cada chamada (os testes mudam o env)
- `log_path(cofre: str, agora: float) -> str`: `<cofre>/04_Archive/orq/avisos-AAAA-MM.jsonl`
- `registrar(texto: str, tipo: str, urgente: bool, dados: dict, cofre: str, agora: float) -> bool`: append de uma linha JSON `{"ts": ISO local, "hub", "tipo", "urgente", "texto"(≤MAX_LOG, com quebras de linha preservadas como \n do JSON), "projeto", "cluster", "jobid", "arquivo"}`. As chaves de `dados` vazias são omitidas. Devolve False em OSError.
- `listar(horas: float, cofre: str, agora: float) -> list[dict]`: lê o mês corrente e o anterior, filtra `ts >= agora - horas*3600`, ignora linha ilegível e devolve em ordem de `ts`.
- `nome_sessao(agora: float, texto: str) -> str`: `orq-av-AAAAMMDD-HHMMSS-<sha1(texto)[:4]>`
- `abrir_sessao(texto: str, dados: dict, runner, hub: str, agora: float, d: str) -> str | None`. Cria a sessão e confirma com `tmux -L <nome> has-session -t <nome>`. Devolve o nome ou None (rc≠0 ou OSError).
  - `AMB = {PATH, ORQ_COFRE, ORQ_STATE, ORQ_HUB, ORQ_PATH_EXTRA}` com os valores do processo atual (os que existirem).
  - PC: `["systemd-run","--user","--collect","--unit",nome,"-p","Type=forking"] + ["--setenv=%s=%s" % kv for kv in AMB] + ["tmux","-L",nome,"new-session","-d","-s",nome,"-x","200","-y","50","-c",cofre, cmd]`
  - access: `["setsid","tmux","-L",nome,...mesmo...]`, com `env K=V ...` de `AMB` no início de `cmd`
  - `cmd` = string montada com `shlex.quote` em cada pedaço: `env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDECODE <claude> --remote-control <"orq: "+texto[:60]> --model haiku --allowedTools <ALLOW_AV> -- <prompt>`
  - `ALLOW_AV = "PushNotification,Read,Grep,Glob,Bash(orq status*),Bash(orq ler *),Bash(orq criterio *),Bash(orq eventos --pendentes),Bash(python3 <cofre>/tools/cofre.py start *)"`. O resto, inclusive `orq submit|cancel|sh`, pede permissão no app (ação só quando o usuário pede).
- `prompt_aviso(texto: str, dados: dict, d: str) -> str`: lê `prompts/aviso.md` e troca `{aviso}`, `{dados}` (uma linha `chave: valor` por dado) e `~/skills/global/orquestrador` → `d`.
- `notificar(texto, urgente=False, tipo=None, dados=None, runner=subprocess.run, fila=FILA, cofre=registro.COFRE, agora=None) -> str`. `tipo` None vira `"problema"` se urgente, senão `"rotina"`. Retornos possíveis:
  - não urgente → `"log"` ou `"falhou"`;
  - urgente `rele` → `"log+push[+email]"` (comportamento atual: fila + cutucar + e-mail);
  - urgente `sessao` → `"log+sessao"`, ou `"log+email"` se `abrir_sessao` falhar;
  - `ORQ_DRY=1` → `"log+sessao-dry"` / `"log+push-dry"`, sem runner algum.

  `"log"` sai do retorno se `registrar` falhar. Não urgente NUNCA toca em `push.queue`.
- `varrer(runner, agora: float, dir_sock: str = None) -> list[str]`. `dir_sock` padrão: `${TMUX_TMPDIR:-/tmp}/tmux-<uid>`. Para cada socket `orq-av-*` em `dir_sock`, roda `tmux -L <nome> display -p -t <nome> '#{<CAMPO_IDADE>}'`:
  - rc≠0 (servidor morto) → `os.unlink` do socket;
  - idade > `OCIOSA_H` h → `tmux -L <nome> kill-server` (no PC a unidade `orq-av-*` termina junto).

  Devolve os nomes mortos. Sem diretório → `[]`.
- CLI:
  - `enviar TEXTO [--urgente] [--tipo {TIPOS}] [--projeto P] [--cluster C] [--jobid J] [--arquivo F]` imprime o retorno;
  - `avisos [--horas 24]` imprime uma linha JSON por aviso;
  - `varrer`.

  `drenar|enfileirar|cutucar` ficam até a Tarefa 4.

- [ ] **Passo 1: escrever os testes que falham** em `tests/test_notificar.py`. Fixture: `cofre` = tmpdir, `agora` fixo (`2026-12-15 10:00` local), runner fake `R` estendido.
  - **Testes que mudam, por mudança de comportamento:** os não urgentes deixam de ir à fila.
    - `test_enfileira_push_sem_email_quando_rc_vivo` vira `test_nao_urgente_so_log`: retorno `"log"`, sem `push.queue`, nenhuma chamada a `tmux`/`mail`.
    - `test_rc_parado_vai_por_email` vira urgente `rele` → `"log+push+email"`.
    - `test_quebra_de_linha_vira_espaco_na_fila`: usar `urgente=True`.
    - `test_drenar_imprime_e_esvazia`: usar `urgente=True` (com `ORQ_AVISO_URGENTE` ausente).
  - `test_registrar_jsonl_campos`: uma linha, `tipo=="debug"`, `projeto=="bazrs3"`, sem chave `cluster` quando o dado é vazio, `texto` com 1500 caracteres não cortado e com 2500 cortado em 2000.
  - `test_log_por_mes`: `log_path(c, agora)` termina em `04_Archive/orq/avisos-2026-12.jsonl`.
  - `test_listar_janela_24h_e_mes_anterior`: avisos em 2026-11-30 23:00 e 2026-12-14 09:00 com `agora` = 2026-12-01 10:00 → só o primeiro entra. Linha "lixo" é ignorada.
  - `test_urgente_rele_igual_hoje`: `push.queue` com o texto, `send-keys -t orq-rc -l DRENAR` chamado e `mail -s` via access.
  - `test_urgente_sessao_pc`: `ORQ_AVISO_URGENTE=sessao`, `ORQ_HUB=pc` → argv começa com `systemd-run --user --collect --unit orq-av-`, contém `tmux -L orq-av-<…> new-session -d -s orq-av-<…>` (mesmo nome nos dois), retorno `"log+sessao"`, nenhuma chamada a `mail` nem a `push.queue`.
  - `test_sessao_pc_setenv`: com `ORQ_COFRE=/x/cofre` e `PATH=/b:/usr/bin` no env, o argv tem `--setenv=ORQ_COFRE=/x/cofre` e `--setenv=PATH=/b:/usr/bin`.
  - `test_urgente_sessao_access_usa_setsid`: o argv começa com `setsid tmux -L orq-av-` e o comando começa com `env ` contendo `ORQ_COFRE=`.
  - `test_sessao_falha_vai_por_email`: o runner devolve rc=1 em `has-session -t orq-av-` → `"log+email"`.
  - `test_sessao_sem_token`: o comando tmux contém `env -u CLAUDE_CODE_OAUTH_TOKEN -u CLAUDECODE` e `--model haiku`.
  - `test_nome_sessao_sem_dois_pontos`: `nome_sessao(agora, "bohr:367330:fim")` casa com `^orq-av-\d{8}-\d{6}-[0-9a-f]{4}$`.
  - `test_aspas_e_cifrao_no_prompt`: texto `"it's $HOME `x`\nfim"`. `shlex.split` do comando (último argv) devolve o prompt contendo literalmente `it's $HOME` e o nome RC começando com `orq: it's`.
  - `test_prompt_aviso_tem_dados`: a saída contém o texto, `cluster: bohr`, `jobid: 367330` e não contém `{aviso}`.
  - `test_dry_urgente_sessao`: `ORQ_DRY=1` → `"log+sessao-dry"`, `r.chamadas == []`, sem `push.queue`.
  - `test_varrer_so_orq_av_ociosa`: `dir_sock` temporário com os arquivos `orq`, `orq-av-A` e `orq-av-B`; o `display` devolve `agora-13h` para A e `agora-1h` para B → `kill-server` só em `-L orq-av-A`, nenhuma chamada com `-L orq ` ou `-L orq-av-B kill`.
  - `test_varrer_socket_orfao`: `display` com rc=1 → o arquivo some e nenhum `kill-server` é chamado.
  - `test_varrer_sem_dir`: `dir_sock` inexistente → `[]`.
  - `test_cli_tipo_invalido`: `main(["enviar","x","--tipo","foo"])` → `SystemExit` ≠ 0.
- [ ] **Passo 2: rodar e ver falhar.** `cd ~/skills/global/orquestrador && python3 -m unittest tests.test_notificar -v` → os testes novos falham com `AttributeError`/assert.
- [ ] **Passo 3: implementar as interfaces acima em `notificar.py`** e criar `prompts/aviso.md`. O prompt (≤ 15 linhas) contém:
  - o aviso (`{aviso}`) e os dados (`{dados}`);
  - "chame PushNotification já, com a 1ª linha do aviso (≤ 200 car.)";
  - "depois espere o usuário; leia o contexto só quando ele escrever (`cofre.py start <projeto>`, `orq status`, `orq ler`)";
  - "ação em job só a pedido dele e só via `orq submit|cancel` (o gate confere as regras duras)";
  - "decisão tomada → registre em `~/cofre/00_State/decisoes.md` e `orq sincronizar`".
  
  Atualizar a docstring do módulo.
- [ ] **Passo 4: rodar e ver passar.** `python3 -m unittest tests.test_notificar -v` → OK. Depois `python3 -m unittest discover -s tests` → os 191 anteriores mais os novos, OK.
- [ ] **Passo 5: ligar o ceifador e o `avisa`.**
  - `cron.sh`, ramo `monitor)`, antes do `exec`: `python3 "$D/notificar.py" varrer >/dev/null 2>&1`.
  - `run_claude.sh:14`: `avisa() { python3 "$D/notificar.py" enviar "$1" ${2---urgente} >/dev/null 2>&1; }`. Hoje o 2º argumento `""` vira `${2:---urgente}` → `--urgente`, um bug que torna "lock ocupado" urgente. A troca para `${2---urgente}` só cai no padrão quando o argumento falta. Na linha 18, trocar o `""` por `"--tipo rotina"` (a expansão `${2---urgente}` sem aspas separa as palavras).
  - Conferir com `bash -n cron.sh run_claude.sh` e com `T=$(mktemp -d); ORQ_DRY=1 ORQ_COFRE=$T bash -c 'D=$PWD; eval "$(sed -n 14p run_claude.sh)"; avisa x "--tipo rotina"; avisa y ""; avisa z'; grep -c '"urgente": false' $T/04_Archive/orq/avisos-*.jsonl` → `2` (x e y; z é urgente).
- [ ] **Passo 6: `.gitattributes` do cofre.** Criar `~/cofre/.gitattributes` com as 2 linhas `merge=union` (logs append-only dos 2 hubs) e commitar no cofre com `git -C ~/cofre add .gitattributes && git -C ~/cofre commit -m "cofre: merge=union nos logs do orquestrador" && git -C ~/cofre push`.
- [ ] **Passo 7: commit no branch `avisos` (sem push na `main`).** `notificar.py`, `prompts/aviso.md`, `cron.sh`, `run_claude.sh`, `tests/test_notificar.py`; mensagem `orquestrador: avisos em log no cofre; urgente por sessão orq-av (comutável)`.

### Tarefa 3: prompts com a nova classificação e o debug autônomo

Os prompts não têm teste unitário. A verificação é por `grep` sobre o prompt renderizado, igual ao `run_claude.sh:56`. Um teste novo trava o essencial.

**Files:**
- Modify: `prompts/comum.md`, `prompts/evento.md`, `prompts/montagem.md`, `prompts/relatorio.md`, `prompts/ronda.md`
- Test: `tests/test_prompts.py` (novo)

**Interfaces (consome):** CLI da Tarefa 2 (`enviar ... --tipo`, `--projeto/--cluster/--jobid/--arquivo`, `avisos --horas 24`).

- [ ] **Passo 1: escrever `tests/test_prompts.py` (falha).** Cada teste lê o arquivo de prompt e checa:
  - `test_comum_limite_debug`: `comum.md` contém `1,5×` e `mesmo nível de teoria`. A LINHA que começa com `**Ajuste no plano** =` contém `funcional` e `malha k` e NÃO contém `cluster`. A linha que começa com `**Não é ajuste**` contém `cluster`. O Passo 3 separa as duas definições, hoje numa linha só (`prompts/comum.md:11`), em duas linhas.
  - `test_comum_lista_urgente`: contém `inacessivel` e `relatório pronto` na regra de notificação, e não contém mais "Urgente só para: decisão do usuário, cancelamento".
  - `test_evento_separa_plano_encerrado`: `evento.md` contém `--tipo paper` e `decisao_usuario` → `--urgente` em linhas distintas.
  - `test_evento_inacessivel_sempre_urgente`: a linha de `inacessivel` contém `--urgente` e não contém `2º evento`.
  - `test_evento_saude_erro_debug`: a linha de `saude erro` contém `--tipo debug`.
  - `test_relatorio_secoes`: `relatorio.md` contém `## Debug (estudo)`, `## Pronto para escrita do paper`, `notificar.py avisos --horas 24` e `--urgente --tipo relatorio`.
  - `test_montagem_submetida_tipo`: `montagem.md` contém `--tipo submetida` e `--tipo debug`.
  - `test_nenhum_prompt_muda_regra_dura`: nenhum prompt contém `--partition` ou `cpus-per-task` (o gate é a fonte).
- [ ] **Passo 2: rodar e ver falhar.** `python3 -m unittest tests.test_prompts -v`.
- [ ] **Passo 3: editar `comum.md`.**
  - Regra 1: "Ajuste no plano → NÃO submeta, `decisoes.md` + `--urgente`. Problema de convergência ou falha técnica → debugue sozinho pela skill, sem pedir aval, e registre o debug (abaixo)."
  - Regra 2: a frase "informe depois" vira "registre como debug".
  - Definição de **Ajuste**, com os valores do design: mudar funcional, base, cutoff, malha k ou material; custo previsto > 1,5× o planejado; etapa com `decisao_usuario: true`.
  - **Não é ajuste** (siga sem perguntar), no MESMO nível de teoria e com custo ≤ 1,5×: mixing/damping, restart, walltime, memória, `$scfiterlimit`/NELM dentro das regras, resubmeter após travamento, trocar de cluster por motivo técnico.
  - Linha "Notificar": `enviar "<texto>" [--urgente] --tipo <rotina|submetida|debug|paper|problema|relatorio> [--projeto P --cluster C --jobid J --arquivo F]`.
    - `--urgente` SÓ para: decisão do usuário, ajuste no plano, falha que você não resolveu, conflito git, `orq doctor` com problema, `inacessivel`, relatório pronto.
    - Todo o resto sem `--urgente` (vai só para o relatório).
  - **Registro de debug** (para estudo do usuário). No `_log` do material, um bloco com `erro`, `evidência`, `diagnóstico`, `correção` e `resultado` (`pendente (job <id>)` até fechar). Depois, `enviar "<projeto> <c>:<jobid>: <erro> → <correção>" --tipo debug --projeto P --cluster C --jobid J --arquivo <_log>`.
- [ ] **Passo 4: editar `evento.md`.**
  - Item "ok e a próxima tem `decisao_usuario`" → `decisoes.md` + `--urgente --tipo problema`.
  - Novo item "ok e não há próxima (plano encerrado)" → resultados no `_log`/nota + `enviar ... --tipo paper` (sem urgente), sem `decisoes.md`.
  - Job sem plano → `--tipo rotina`.
  - `falha` → correção dentro do limite vira `orq montar` + `--tipo debug`; fora do limite, `decisoes.md` + `--urgente`.
  - `saude erro` → conferir o dir e registrar como debug (`--tipo debug`), sem cancelar.
  - `saude` confirmada → `orq montar ... --cancelar`; o aviso deixa de ser urgente e vira `--tipo debug` (o cancelamento por saúde é debug autônomo).
  - `inacessivel` → SEMPRE `--urgente --tipo problema --cluster <c>`.
- [ ] **Passo 5: editar `montagem.md`.**
  - Item 5: referência à definição nova de Ajuste.
  - Item 6: `enviar "<projeto>: <etapa> → submetida (<jobid>)" --tipo submetida --projeto P`.
  - Correção aplicada → completar o bloco de debug no `_log` + `--tipo debug`.
  - Item 2 (advisor antes de submit/cancel) fica como está: não é aval do usuário.
- [ ] **Passo 6: editar `relatorio.md`.**
  - Ler `python3 ~/skills/global/orquestrador/notificar.py avisos --horas 24`.
  - Seções, nesta ordem:
    1. Decisões abertas.
    2. `## Pronto para escrita do paper`: avisos `paper`, com projeto, resultado-chave e o caminho da nota.
    3. Por cluster → projeto (como hoje).
    4. `## Debug (estudo)`: um item por aviso `debug`, com erro, evidência, diagnóstico, correção e resultado, lidos do `_log` em `arquivo`. O resultado `pendente` é cruzado com `orq status`.
    5. `## Avisos urgentes das últimas 24 h` (só a lista).
  - Aviso final: `enviar "relatório <data> pronto: ... → ~/cofre/04_Archive/relatorios/<data>.md" --urgente --tipo relatorio --arquivo <caminho>`.
- [ ] **Passo 7: editar `ronda.md`.**
  - Item 1 (`doctor`) ganha `--urgente --tipo problema`.
  - Item 5 ganha `--tipo rotina`.
- [ ] **Passo 8: rodar e ver passar.** `python3 -m unittest discover -s tests` → OK. Renderizar o prompt da fase 1 e conferir que não sobrou `~/cofre` cru: `sed -e "s#~/cofre#$HOME/cofre#g" prompts/comum.md prompts/verificar.md prompts/evento.md | grep -c '~/cofre'` → `0`.
- [ ] **Passo 9: commit no branch** `orquestrador: prompts com push só para problema, debug autônomo e relatório com Debug (estudo)/paper`.
- [ ] **Passo 10: merge na `main`, Tarefas 2+3 juntas.** `python3 -m unittest discover -s tests` verde no branch, depois `git -C ~/skills merge --ff-only avisos` e `git -C ~/skills push`, fora de uma rodada em curso (`flock -n ~/.local/state/orquestrador/lock.claude true` → rc 0). Na access, o `run_claude` seguinte puxa sozinho; conferir com `ssh access 'git -C ~/skills log --oneline -1'`.

### Tarefa 4: limpeza do relé (só depois do spike)

**4A, spike passou:**

**Files:** `cron.sh`, `systemd/orq-rc.service` (apagar), `instalar.sh:27`, `orq.py:712-714`, `notificar.py` (`_rc_vivo`, `cutucar`, `drenar`, `enfileirar`, `FILA`, modo `rele`), `tests/test_notificar.py`, `tests/test_menores.py:224-229`, `~/.config/orquestrador/env` (PC e access).

- [ ] **Passo 1: testes primeiro.**
  - `test_menores.TestDoctorSocketOrq` vira `test_doctor_nao_exige_orq_rc`: o runner sem `orq-rc` não gera a linha "sessão de push".
  - `test_notificar`: remover `TestDrenar`, `TestEnfileirar` e os testes do modo `rele`.
  - Novo `test_padrao_e_sessao`: sem `ORQ_AVISO_URGENTE` → argv com `orq-av-`.
  - Rodar e ver os 2 novos falharem.
- [ ] **Passo 2: remover o código.**
  - `notificar.py`: `MODO` padrão `"sessao"`. Manter o ramo `rele` só se o usuário quiser o relé como reserva (pergunta 4); senão, apagar.
  - `orq.py` doctor: trocar a checagem de `orq-rc` por "`tmux` e `systemd-run` (PC) no PATH".
  - `cron.sh`: apagar `rc_sessao`, os ramos `rc`/`rc-direto` e o reinício/recutucar do `monitor)`; manter `varrer`.
  - Apagar `systemd/orq-rc.service`. Em `instalar.sh:27`, tirar `orq-rc.service` e acrescentar `systemctl --user disable --now orq-rc.service 2>/dev/null || true`.
- [ ] **Passo 3: `python3 -m unittest discover -s tests`** → OK.
- [ ] **Passo 4: desligar nos hubs.**
  - PC: `bash instalar.sh`, depois `systemctl --user is-enabled orq-rc.service` → `disabled` ou `not-found`, e `tmux -L orq ls` → sem `orq-rc`.
  - Access: `ssh access 'tmux -L orq kill-session -t orq-rc; crontab -l | grep -c orq-rc'` → `0`.
  - Nos dois: apagar `push.queue`, `rc.reinicio` e `rc.semana` do estado.
- [ ] **Passo 5: commit, merge `--ff-only` na `main` e push** (`orquestrador: aposenta o relé orq-rc (avisos urgentes por sessão orq-av)`). Fazer isso ANTES do Passo 4: o desligamento nos hubs só depois que a access puxou o código novo.

**4B, spike falhou em (b) (plano B do design):** relé único + sessão sob demanda.
- [ ] O `ORQ_AVISO_URGENTE` fica `rele`, e o código do modo `sessao` permanece, desligado.
- [ ] Na sessão `orq-rc`, `rc_sessao` ganha no prompt: "se o usuário pedir para tratar um aviso, rode `python3 $D/notificar.py enviar '<aviso>' --urgente` com `ORQ_AVISO_URGENTE=sessao` e diga o nome da sessão aberta". Isso exige `Bash(ORQ_AVISO_URGENTE=sessao python3 $D/notificar.py enviar *)` no `--allowedTools`.
- [ ] Teste `test_cron_rc_permite_abrir_sessao`, com `grep` em `cron.sh`, e commit `orquestrador: plano B de avisos (relé + sessão sob demanda)`.

### Tarefa 5: documentação e verificação ponta a ponta (`ORQ_DRY=1`)

**Files:** `esquema.md` (§Push reescrita; nova §Avisos; §Armadilhas com o que o spike achou), `docs/2026-12-15-avisos-design.md` (status "implementado"), `~/cofre/02_Memory/meta/orquestrador.md`.

- [ ] **Passo 1: `esquema.md`.**
  - Nova §Avisos: formato JSONL de `avisos-AAAA-MM.jsonl` (campos da Tarefa 2), `TIPOS`, regra urgente/log, `ORQ_AVISO_URGENTE`, sessões `orq-av-*` (um socket tmux por sessão, unidade `systemd-run` no PC), ceifador de 12 h e `ALLOW_AV`.
  - §Push: reescrever conforme 4A ou 4B.
  - §Modelos por fase: anotar o debug autônomo e o limite.
- [ ] **Passo 2: ponta a ponta do `notificar` em DRY**, com cofre falso:
  ```bash
  T=$(mktemp -d); export ORQ_DRY=1 ORQ_COFRE=$T ORQ_STATE=$T/estado
  cd ~/skills/global/orquestrador
  python3 notificar.py enviar "rotina x" --tipo rotina           # → log
  python3 notificar.py enviar "bazrs3 4003113: SCF → damping" --tipo debug --projeto bazrs3   # → log
  python3 notificar.py enviar "bohr inacessivel" --urgente --cluster bohr   # → log+sessao-dry (4A) | log+push-dry (4B)
  python3 notificar.py avisos --horas 24 | wc -l                 # → 3
  ls $T/estado/push.queue 2>/dev/null                             # → nada
  ls ${TMUX_TMPDIR:-/tmp}/tmux-$(id -u)/ | grep -c orq-av          # → 0
  ```
- [ ] **Passo 3: ponta a ponta com Claude, numa rodada Haiku real, sem efeito.** Rodar no horário do PC (seg–sex 08:30–17:00), com `ORQ_GIT=0` e com `orq lider` neutralizado. O `run_claude.sh` chama `orq lider --minutos 75`, que mexe na concessão REAL na access. O `ORQ_PATH_EXTRA` não serve para isso, porque `run_claude.sh:11` põe `$D/bin` antes dele. A saída é copiar o orquestrador do worktree para `$T/orq` (`cp -a`) e trocar `$T/orq/bin/orq` por um wrapper: `#!/bin/bash` + `[ "$1" = lider ] && exit 0; exec python3 $T/orq/orq.py "$@"`. `bin/orq` é symlink para `../orq.py`: fazer `rm $T/orq/bin/orq` ANTES de escrever o wrapper, senão a escrita sobrescreve `$T/orq/orq.py`. Depois, rodar `bash $T/orq/run_claude.sh ...` em vez de `run_claude.sh`. Também rodar fora de uma rodada real (`flock -n ~/.local/state/orquestrador/lock.claude true`), porque o `lock.claude` falso não impede paralelismo. Copiar o cofre: `cp -a ~/cofre $T/cofre`. Na cópia, acrescentar a `00_State/orq_eventos.jsonl` um evento sintético: `{"id":"bohr:-:inacessivel:1","ts":"…","tipo":"inacessivel","cluster":"bohr","jobid":"-","projeto":"-","detalhe":"teste DRY"}`. Rodar:
  ```bash
  ORQ_DRY=1 ORQ_GIT=0 ORQ_COFRE=$T/cofre ORQ_STATE=$T/estado bash $T/orq/run_claude.sh evento
  ORQ_DRY=1 ORQ_GIT=0 ORQ_COFRE=$T/cofre ORQ_STATE=$T/estado bash $T/orq/run_claude.sh relatorio
  ```
  Esperado:
  - `$T/cofre/04_Archive/orq/avisos-*.jsonl` tem uma linha `inacessivel` com `"urgente": true` e uma `relatorio` com `"urgente": true` e `arquivo`;
  - `$T/cofre/04_Archive/relatorios/<hoje>.md` tem `## Debug (estudo)` e `## Pronto para escrita do paper`;
  - `$T/estado/logs/*-evento.ok` e `*-relatorio.ok` existem;
  - nenhum e-mail, nenhuma sessão `orq-av` e `git -C ~/cofre status` sem mudança.
  
  Custo: 2 rodadas Haiku.
- [ ] **Passo 4: suíte completa.** `python3 -m unittest discover -s tests` → OK, com o total impresso.
- [ ] **Passo 5: cofre.** Em `orquestrador.md` `## Pendente`, marcar `[x]` "implementar o design de avisos" com a data e acrescentar `- [ ] (ia) após 1 semana: contar sessões orq-av abertas e avisos por tipo (avisos-AAAA-MM.jsonl); ajustar se inacessivel gerar push demais — AAAA-MM-DD`. Depois, `cofre-sync`.
- [ ] **Passo 6: commit no branch, merge `--ff-only` na `main` e `git -C ~/skills push`** (`orquestrador: esquema e verificação do novo fluxo de avisos`).

## Perguntas ao usuário (antes da Tarefa 2)
1. Log de avisos no cofre (`04_Archive/orq/avisos-AAAA-MM.jsonl`, visível aos 2 hubs) em vez de no estado local, como diz o design. Ok?
2. Urgente no modo `sessao`: e-mail só quando a sessão não sobe, ou e-mail sempre junto, como reserva?
3. `inacessivel` sempre push, com a deduplicação atual de 6 h do monitor: um cluster fora por um fim de semana dá ~8 pushes e 8 sessões. Aceita, ou um push por queda (até o cluster voltar)?
4. Depois do spike: apagar o modo `rele` ou mantê-lo como reserva comutável?
5. Quando o Roberto faz o teste (b) do spike (tocar no push no celular)?
