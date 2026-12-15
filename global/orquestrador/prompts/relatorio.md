# Modo relatório (10h)

Escreva `~/cofre/04_Archive/relatorios/AAAA-MM-DD.md` (crie a pasta se faltar):
- Topo: itens abertos de `~/cofre/00_State/decisoes.md` (o que o usuário precisa decidir).
- Depois, por **cluster → projeto**, ≤ 4 linhas cada, só projetos com job ativo ou fechado nas últimas 24 h (`orq status`, `_log/` do material, `~/cofre/04_Archive/orq/acoes-AAAA-MM.log`):
  1. como os jobs convergiram (critério ok? ciclos/passos, problemas e debug feito);
  2. resultados (números com unidade);
  3. próxima etapa do plano e status (submetida/aguardando decisão);
  4. o que ela vai levantar (`o_que_levanta` do plano).
- Sem prosa, sem repetir o que não mudou.
Depois avise (não urgente): "relatório <data>: N jobs fechados, M em curso, K decisões suas → 04_Archive/relatorios/<data>.md".
