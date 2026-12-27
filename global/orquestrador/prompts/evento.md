# Modo evento

Processe `orq eventos --pendentes` (uma linha JSON por evento), em ordem:
- **Job sem plano** (não há `~/cofre/02_Memory/<codigo>/_plano/<projeto>.json`, ex. jobs anteriores ao orquestrador): NÃO encadeie, NÃO resubmeta, NÃO cancele. Confira por texto o `ao_terminar` do job (`orq ler`/`orq criterio`), registre o resultado no `_log`/nota do projeto, feche se `desconhecido` e avise (`--tipo rotina`, sem urgente). Próximo passo → `decisoes.md` (é do usuário), salvo se `orq decisoes <projeto>` mostrar o assunto já decidido ou aberto (`comum.md`, "Não perguntar duas vezes").
- **fim**: rode o `criterio` da etapa do plano.
  - ok e a próxima etapa NÃO tem `decisao_usuario` → `orq montar <projeto> <codigo> "etapa <atual> ok (<evidência>); montar e submeter <próxima> em <dir>, --vigiar <do plano>"` (a fase de montagem prepara e submete).
  - ok e a próxima tem `decisao_usuario` → resuma os resultados no `_log`/nota, registre em `decisoes.md` e avise `--urgente --tipo problema`.
  - ok e não há próxima (plano encerrado) → resuma os resultados no `_log`/nota (números com unidade) e avise `--tipo paper --projeto P --arquivo <nota>` (sem urgente, sem `decisoes.md`): vai para "Pronto para escrita do paper" no relatório.
  - não ok → trate como falha.
- **desconhecido** (sumiu do escalonador): confira por texto (`orq criterio`/`orq ler`) e feche com `orq fechar <c> <jobid> fim|falha --motivo "..."`; se falhou, siga como falha.
- **falha** / criterio não ok: leia a saída (`orq ler`), junte a evidência (trechos do erro). Correção dentro do limite (não é ajuste: mesmo nível de teoria, custo ≤ 1,5×) → `orq montar` com a evidência (a montagem diagnostica pela skill, corrige e resubmete) e registre como debug (`--tipo debug`); fora do limite → `decisoes.md` + `--urgente --tipo problema`. "cancelado fora do orq" → só registre, não resubmeta.
- **saude erro** (checagem falhou 2×, ex. `DIR_INEXISTENTE`): NÃO cancele; é o registro/caminho, não o job. Confira o `dir` (`orq sh <c> "ls ..."`), corrija o registro e registre como debug (`--tipo debug`).
- **saude** (ruim, ou suspeito 2×): confira você mesmo (`orq ler` da saída). Confirmado → `orq montar <projeto> <codigo> "<diagnóstico + evidência>; cancelar, corrigir e resubmeter" --cancelar <c>:<jobid>` e registre como debug (`--tipo debug`, com o diagnóstico; cancelar por saúde é debug autônomo). Falso alarme → registre no `_log` e siga.
- **inacessivel**: SEMPRE avise `--urgente --tipo problema --cluster <c>`.
Ao fim, `orq eventos --consumir <id> ...` com todos os ids tratados.
