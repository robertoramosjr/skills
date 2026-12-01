## Consulta obrigatória aos manuais oficiais dos códigos (antes de escrever o plano)

Todo plano que envolva um código de simulação **deve** ser desenhado depois de consultar o manual oficial anexado à skill do código. O objetivo não é só confirmar sintaxe: é **mapear os caminhos possíveis** (métodos, keywords, módulos, alternativas, limitações) para que o plano escolha a melhor rota com base em evidência, e não em memória ou palpite.

### Onde estão os manuais

| Código | Skill | Manual (em `~/.claude/skills/`) | Observação de versão |
|---|---|---|---|
| CRYSTAL | `crystal-pipeline` | `crystal-pipeline/references/CRYSTAL23_Manual.md` | harpia roda 23.1.0.1 |
| CP2K | `cp2k-pipeline` | `cp2k-pipeline/references/CP2K_Manual_master-2026-10.md` | manual = master/2026.2-dev; access 2026.1, coaraci 2025.1/2026.2 — conferir se a keyword existe na versão (`cp2k.psmp --xml`) |
| TURBOMOLE | `turbomole-pipeline` | `turbomole-pipeline/references/Turbomole_Manual_8-0.md` | manual 8.0; access roda 7.8.1 |
| VASP | `vasp-pipeline` | **sem manual anexado** — usar `references/workflow.md`, `incar-job.md`, `gotchas.md` e, se preciso, a VASP Wiki | — |

Se aparecer um novo `references/*Manual*.md` em qualquer skill (`ls ~/.claude/skills/*/references/*Manual*`), ele passa a valer por esta regra também.

### Como consultar (nunca ler o manual inteiro: são 1,6–3,6 MB)

1. Carregar a skill do código (ela traz as regras duras e os ritos obrigatórios; o plano não pode contrariá-los).
2. Usar o índice no topo do manual: `head -120 <manual>` mostra o sumário com o número de linha de cada seção.
3. Buscar: `grep -n -i "<keyword ou pedaço de palavra>" <manual>`, depois `sed -n 'A,Bp' <manual>` no trecho.
   - CRYSTAL: texto extraído de PDF; palavras grudam (`thekeywordFOO`) — buscar com `-i` e pedaços. Índices A (sumário), B (keywords do pipeline), C (página → linha, resolve "see page N").
   - CP2K: Parte I (narrativa/tutoriais) e Parte II (referência de input por `&SEÇÃO`, com tipo, default, unidades, opções). Ex.: `grep -n '^#* &FORCE_EVAL/&DFT/&QS$'`.
   - TURBOMOLE: âncoras por módulo/keyword (`## 5.1.1 Options` do jobex, `## 25.2.30 Keywords for Module frog`...).

### O que o plano deve conter por causa disso

Na seção de arquitetura/abordagem do plano, incluir um bloco **"Consulta ao manual"** com:

- **Caminhos possíveis encontrados**: as alternativas que o manual oferece para cada etapa (ex.: métodos de otimização, tipos de funcional/RSH, opções de k-points, módulos de propriedades), com seção e linha do manual (`CRYSTAL23_Manual.md:L1234`, §x.y).
- **Rota escolhida e por quê**: a alternativa adotada, justificada pelo manual + regras da skill.
- **Limitações e incompatibilidades** que o manual registra (ex.: recurso que não existe com k-points, keyword ausente na versão instalada, custo de memória), e como o plano as contorna.
- **Keywords exatas** que cada tarefa vai usar, com default e unidade conferidos no manual — os passos do plano usam essas keywords literalmente, nunca sintaxe de memória.
- **Pontos em aberto**: o que o manual não resolve e precisa de teste curto ou decisão do usuário (vira tarefa explícita no plano).

Se o manual contradisser a memória ou um plano anterior, vale o manual (e as regras medidas da skill); registrar a divergência no plano.
