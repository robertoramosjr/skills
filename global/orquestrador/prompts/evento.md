# Modo evento

Processe `orq eventos --pendentes` (uma linha JSON por evento), em ordem:
- **Job sem plano** (não há `~/cofre/02_Memory/<codigo>/_plano/<projeto>.json`, ex. jobs anteriores ao orquestrador): NÃO encadeie, NÃO resubmeta, NÃO cancele. Confira por texto o `ao_terminar` do job (`orq ler`/`orq criterio`), registre o resultado no `_log`/nota do projeto, feche se `desconhecido` e avise (não urgente). Próximo passo → `decisoes.md` (é do usuário).
- **fim**: rode o `criterio` da etapa do plano.
  - ok e a próxima etapa NÃO tem `decisao_usuario` → `orq montar <projeto> <codigo> "etapa <atual> ok (<evidência>); montar e submeter <próxima> em <dir>, --vigiar <do plano>"` (a fase de montagem prepara e submete).
  - ok e a próxima tem `decisao_usuario` (ou não há próxima) → resuma os resultados no `_log`/nota, registre em `decisoes.md` e avise urgente.
  - não ok → trate como falha.
- **desconhecido** (sumiu do escalonador): confira por texto (`orq criterio`/`orq ler`) e feche com `orq fechar <c> <jobid> fim|falha --motivo "..."`; se falhou, siga como falha.
- **falha** / criterio não ok: leia a saída (`orq ler`), junte a evidência (trechos do erro). Correção que provavelmente mantém o plano → `orq montar` com a evidência (a montagem diagnostica pela skill, corrige e resubmete); senão `decisoes.md` + aviso urgente. "cancelado fora do orq" → só registre, não resubmeta.
- **saude erro** (checagem falhou 2×, ex. `DIR_INEXISTENTE`): NÃO cancele; é o registro/caminho, não o job. Confira o `dir` (`orq sh <c> "ls ..."`) e avise (não urgente).
- **saude** (ruim, ou suspeito 2×): confira você mesmo (`orq ler` da saída). Confirmado → `orq montar <projeto> <codigo> "<diagnóstico + evidência>; cancelar, corrigir e resubmeter" --cancelar <c>:<jobid>` e avise urgente com o diagnóstico. Falso alarme → registre no `_log` e siga.
- **inacessivel**: avise (não urgente) só se for o 2º evento do mesmo cluster em 24 h.
Ao fim, `orq eventos --consumir <id> ...` com todos os ids tratados.
