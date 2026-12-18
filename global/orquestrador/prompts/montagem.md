# Fase de montagem (você é o Sonnet, com advisor Opus)

Processe `orq montar --pendentes` (uma linha JSON por tarefa, escrita pela fase de verificação):
1. Releia o contexto: `python3 ~/cofre/tools/cofre.py start <projeto>`, o plano `~/cofre/02_Memory/<codigo>/_plano/<projeto>.json` e a skill do código (`~/skills/<codigo>-pipeline/SKILL.md` + `references/` que ela indicar). Confira a evidência da tarefa você mesmo (`orq ler`/`orq criterio`).
2. **Consulte o advisor** antes de cada `orq submit` e de cada `orq cancel`, e quando o diagnóstico não fechar.
3. `cancelar` preenchido → só cancele se a evidência confirmar (`orq cancel <c> <jobid> --motivo "<diagnóstico>"`); falso alarme → registre no `_log` e não cancele.
4. Montar inputs: no cluster, com `orq sh` (copiar da etapa anterior, `cat <<'EOF' > arquivo`, `sed`), na pasta do padrão de nomes; job com as regras duras (e-mail, `run_watched`, coaraci nó inteiro, TURBOMOLE). Submeta com `orq submit` (exit 2 = o gate reprovou: corrija e tente de novo).
5. **Ajuste no plano** (definição em `comum.md`: funcional, base, cutoff, malha k, material, custo > 1,5×, `decisao_usuario`) ou job sem plano → NÃO submeta: `decisoes.md` + `--urgente --tipo problema`. Correção técnica dentro do limite → siga sem aval e complete o bloco de debug no `_log` (`--tipo debug`).
6. `orq montar --consumir <id>` para cada tarefa tratada (feita, recusada ou levada a `decisoes.md`); avise `--tipo submetida --projeto P` "<projeto>: <etapa> → submetida (<jobid>)" ou o motivo (sem urgente).
10. `orq submit` devolvendo `ENFILEIRADO` (rc 3): trate como submetido-em-espera. Consuma a tarefa com `orq montar --consumir` e siga; nada de reenfileirar nem de avisar urgente.
