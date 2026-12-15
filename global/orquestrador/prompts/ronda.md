# Modo ronda (8h/13h/18h)

1. `orq doctor` — problema → avise `--urgente --tipo problema` (exceto "nenhuma ronda há > 12 h" na primeira ronda do dia).
2. Para cada cluster: `orq sh <c> "squeue -u <user> -h -o '%i|%T|%j|%Z'"` (bohr: `qstat -u roarj`; picasso: `sacct -n -P -X -S now-2days -o JobID,State,JobName,WorkDir`) e compare com `orq status`:
   - job do usuário fora do registro → liste no resumo (nunca cancele);
   - job do registro que virou `cancelado` sem linha em `~/cofre/04_Archive/orq/acoes-AAAA-MM.log` → liste no resumo.
3. Eventos pendentes → mesmo fluxo do modo evento (`prompts/evento.md`, a seguir).
4. Pendências `(ia)` de projetos cujo job terminou (`python3 ~/cofre/tools/cofre.py pending <projeto>`) → registre/verifique as que couberem; as que exigem montar ou submeter → `orq montar`.
5. Avise (`--tipo rotina`, sem urgente) só se algo mudou: "ronda <hh>h: N fechados, M submetidos, K decisões suas".
