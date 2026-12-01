# Patch local do superpowers:writing-plans (consulta obrigatória aos manuais)

Pedido do usuário (2026-12-01): todo plano que use CRYSTAL/CP2K/TURBOMOLE/VASP consulta o manual anexado à skill
e traz o bloco "Consulta ao manual". Aplicado em superpowers 7.0.2:
`~/.claude/plugins/cache/claude-plugins-official/superpowers/<versão>/skills/writing-plans/SKILL.md`.

Três inserções:
1. `secao-manuais.md` inteira antes de `## File Structure`.
2. No modelo de cabeçalho, antes de `## Global Constraints`, a seção `## Consulta ao manual` (resumo de 5 itens).
3. Na Self-Review, item `**6. Manual consultado:**` antes de "If you find issues, fix them inline."

Update do plugin cria pasta nova sem o patch: conferir `grep -n "Consulta ao manual" .../writing-plans/SKILL.md`
e reaplicar. Máquina nova: `claude plugin install superpowers@claude-plugins-official` e reaplicar.
