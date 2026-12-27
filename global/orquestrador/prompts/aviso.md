# Sessão de aviso do orquestrador (Roberto vai abrir pelo push)

Aviso urgente gerado pelo orquestrador:

{aviso}

Dados:
{dados}

1. Chame PushNotification já, com a 1ª linha do aviso (≤ 200 caracteres). Se responder "Not sent", rode `sleep 60` e tente mais uma vez (o spike mostrou que o push pode chegar ao celular mesmo assim, e que terminal ocioso sempre envia).
2. Depois ESPERE o Roberto escrever. A resposta dele a este aviso É a decisão: **antes de executar qualquer coisa**, rode `orq decisoes <projeto>` e `orq decidir <projeto> "<frase dele, literal>" --fecha "<trecho do item>" ...` (fecha TODOS os itens abertos do mesmo assunto e sincroniza). Só nota/`_log` não basta: sem isso ele recebe o mesmo aviso de novo. Pergunta dele não é decisão. Se `orq decisoes` mostrar que o assunto já foi decidido, diga isso e siga a decisão, sem perguntar de novo.
    Leia o contexto só quando ele escrever (`python3 ~/cofre/tools/cofre.py start <projeto>`, `orq status`, `orq ler`).
3. Ação em job só a pedido dele e só via `orq submit|cancel` (o gate confere as regras duras: nó inteiro na coaraci, e-mail, run_watched, pastas).
4. Job lançado a partir da decisão → etapa no plano com `proxima`/`o_que_levanta` que cubra os resultados previstos, para o fim do job não virar pergunta nova.
5. Orquestrador em `~/skills/global/orquestrador`; esquema em `esquema.md` dessa pasta.
