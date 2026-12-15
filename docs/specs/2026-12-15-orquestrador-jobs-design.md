# Orquestrador de jobs multi-cluster — design (2026-12-15)

Pedido do usuário (2026-12-15): centralizar no PC o acompanhamento dos jobs em harpia, access, picasso, coaraci e bohr, para não precisar entrar em cada cluster.

## Regras do usuário (texto-fonte)
1. **Cadeia de jobs.** Se o plano do projeto está traçado e o cálculo converge como previsto, seguir para a próxima etapa sem perguntar.
   - Gate: ajuste no plano → avisar o usuário e decidir junto.
   - Problema de convergência → debugar sozinho e informar depois o que foi feito.
2. **Saúde vigiada a cada 20–30 min** em dois casos: (a) método novo; (b) método conhecido em material novo.
   - Saúde ruim → cancelar, debugar pela skill e resubmeter se a correção não muda o plano; informar depois (resposta do usuário: "Cancelar e já corrigir").
3. **Rondas fixas às 8h, 13h e 18h, e ao fim de cada job.** Em cada ronda:
   - ver o que terminou nos 5 clusters;
   - preparar a próxima etapa ou debugar, pela skill de pipeline;
   - avaliar se o plano precisa de ajuste (regra 1);
   - atualizar o cofre.
4. **Relatório diário às 10h**, sucinto, por projeto e por cluster: como convergiu, resultados, próxima etapa e o que ela vai levantar.
5. **Projeto novo** é combinado numa sessão interativa: plano, primeiros inputs e cluster. Depois segue automático. Deve haver mobilidade entre clusters.

## Decisões fechadas (2026-12-15)
- **Hub = este PC** (rede UNESP, AS53166).
  - É a única máquina que alcança os 5 clusters: a harpia é fechada para fora da UNESP (coaraci → harpia dá timeout).
  - Fica sempre ligado, sem suspensão.
  - Nuvem descartada: tarefas agendadas lá rodam no mínimo de hora em hora; SSH de saída não é documentado; não há onde guardar chave com segurança.
- **Dead-man switch:** healthchecks.io (grátis). O monitor faz ping; sem ping, o usuário recebe e-mail.
- **Canal de aviso:** push do app Claude. Backup: e-mail via `mail` na access (não exige credencial no PC). WhatsApp descartado pelo usuário.
- **Autonomia:** cancelar e corrigir sozinho só jobs do registro marcados como vigiados; nunca por nome ou padrão.
- **Duas camadas:**
  - Monitor determinístico, sem LLM, a cada 20 min.
  - `claude -p` headless só em eventos (fim, saúde ruim), nas rondas e no relatório. Uma LLM a cada 20 min em 27 projetos seria caro e desnecessário.
- **Submissão autônoma** só pelo `orq submit`, que passa antes pelo gate determinístico das regras duras (e-mail, `run_watched`, nó inteiro na coaraci, parâmetros do TURBOMOLE, nomes de pasta).
- **Estado:**
  - Registro `~/cofre/00_State/jobs.json` (fonte).
  - Plano por material em `~/cofre/02_Memory/<codigo>/_plano/<material>.json`.
  - `running_jobs.md` "Rodando/na fila" passa a ser vista gerada a partir do registro.
- **Código:** `~/skills/global/orquestrador/` (stdlib). Chega aos clusters por `git pull`; `remote_check.py` e `gate.py` rodam lá.
- **Mobilidade:** rsync com o PC como relay, mesmo caminho relativo `work_<codigo>/<material>/` nos dois lados.

## Hub duplo (decisão do usuário, 2026-12-15, substitui "Hub = este PC")
- PC = hub seg–sex 08:30–17:00 (horário de trabalho do usuário); access = hub principal fora disso.
- Quem age é decidido por **concessão** (lease) em `~/.local/state/orquestrador/lease.json` NA ACCESS, com `flock` lá (única máquina que os dois alcançam):
  - PC só age se renovou a concessão dentro da janela.
  - Access age se a concessão expirou (falha do PC → assume em ≤ 40 min).
  - Fora da janela o PC libera a concessão se não estiver rodando.
- Chave dedicada `~/.ssh/id_orq` na access (comentário `orq-hub-access`), autorizada pelo usuário em 2026-12-15 em harpia, gate-unicamp, coaraci, bohr, picasso e access. SSH com `user@host` explícito e ProxyCommand pelo gate (independe do `~/.ssh/config`).
- Registro, planos e `acoes` vão para o git do cofre a cada mudança (failover sem estado velho). `orq submit` recusa pasta que já tem job ativo no cluster (idempotente).

## Pré-requisitos do usuário
- `ssh-copy-id harpia` e `ssh-copy-id bohr`: a chave é oferecida e recusada nos dois.
- `claude setup-token`: token de 1 ano para o headless.
- Criar o check no healthchecks.io.
- Instalar o CLI `claude` no PATH do PC.
- Desativar a suspensão do PC.
