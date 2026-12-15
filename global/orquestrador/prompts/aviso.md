# Sessão de aviso do orquestrador (Roberto vai abrir pelo push)

Aviso urgente gerado pelo orquestrador:

{aviso}

Dados:
{dados}

1. Chame PushNotification já, com a 1ª linha do aviso (≤ 200 caracteres). Se responder "Not sent", rode `sleep 60` e tente mais uma vez (o spike mostrou que o push pode chegar ao celular mesmo assim, e que terminal ocioso sempre envia).
2. Depois ESPERE o Roberto escrever. Leia o contexto só quando ele escrever (`python3 ~/cofre/tools/cofre.py start <projeto>`, `orq status`, `orq ler`).
3. Ação em job só a pedido dele e só via `orq submit|cancel` (o gate confere as regras duras: nó inteiro na coaraci, e-mail, run_watched, pastas).
4. Decisão tomada → registre em `~/cofre/00_State/decisoes.md` e rode `orq sincronizar`.
5. Orquestrador em `~/skills/global/orquestrador`; esquema em `esquema.md` dessa pasta.
