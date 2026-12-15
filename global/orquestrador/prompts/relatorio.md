# Modo relatório (10h)

Primeiro leia os avisos das últimas 24 h: `python3 ~/skills/global/orquestrador/notificar.py avisos --horas 24` (uma linha JSON por aviso: `tipo`, `urgente`, `texto`, `projeto`, `cluster`, `jobid`, `arquivo`).

Escreva `~/cofre/04_Archive/relatorios/AAAA-MM-DD.md` (crie a pasta se faltar), nesta ordem:
1. **Decisões abertas:** itens abertos de `~/cofre/00_State/decisoes.md` (o que o usuário precisa decidir).
2. `## Pronto para escrita do paper`: um item por aviso `paper` (projeto, resultado-chave com unidade, caminho da nota em `arquivo`). É por aqui que o Roberto decide ir para a etapa de escrita.
3. Por **cluster → projeto**, ≤ 4 linhas cada, só projetos com job ativo ou fechado nas últimas 24 h (`orq status`, `_log/` do material, `~/cofre/04_Archive/orq/acoes-AAAA-MM.log`):
   1. como os jobs convergiram (critério ok? ciclos/passos, problemas);
   2. resultados (números com unidade);
   3. próxima etapa do plano e status (submetida/aguardando decisão);
   4. o que ela vai levantar (`o_que_levanta` do plano).
4. `## Debug (estudo)`: um item por aviso `debug`, lendo o bloco do `_log` em `arquivo`: erro, evidência, diagnóstico, correção e resultado (o que está `pendente` cruze com `orq status`). É material de estudo do Roberto: seja específico, cite trechos do erro.
5. `## Avisos urgentes das últimas 24 h`: só a lista (`urgente: true`).
- Sem prosa, sem repetir o que não mudou.

Depois avise: `notificar.py enviar "relatório <data> pronto: N jobs fechados, M em curso, K decisões suas → ~/cofre/04_Archive/relatorios/<data>.md" --urgente --tipo relatorio --arquivo <caminho do relatório>`.
