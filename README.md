# skills

Skills do Claude Code do Roberto (Turbomole, VASP, CP2K). Cada pasta é uma skill (`SKILL.md` + `references/`).

| Skill | Quando aciona |
|---|---|
| `turbomole-pipeline` | começar/retomar/depurar estudo em TURBOMOLE (DFT, TD-DFT, IR, DOS, funil de confôrmeros, pKa/COSMO) |
| `vasp-pipeline` | cálculos VASP PAW-PBE (convergência 2×/1.125×ENMAX, slabs, defeitos, datasets ML) |
| `cp2k-pipeline` | cálculos CP2K (CUTOFF/REL_CUTOFF 2D, k-mesh, CELL_OPT, bandas, PDOS, slabs, híbridos) |
| `crystal-pipeline` | cálculos CRYSTAL23 (rito: k-points → FULLOPTG ≈ ISIF=3 → ATOMONLY ≈ ISIF=2 → DOS/bandas GGA e híbrido via properties) |
| `cofre-sync` | atualizar o cofre ao fim de sessão, garantir pendências, aposentar projetos concluídos |
| `research-paper-writing` | redigir/revisar Abstract, Intro, Method, Experiments; fluxo de parágrafos; auto-revisão adversarial (terceiros: Master-cai/Research-Paper-Writing-Skills @77e7c2c, MIT) |
| `academic-figure-skill` | figuras científicas para Nature/Cell/Science (matplotlib/R, specs de revista, QA) (terceiros: TingxiYu/academic-figure-skill @1df9940; assets ~137 MB) |
| `frontend-slides` | apresentações HTML animadas (16:9 fixo) ou conversão de PPTX→web; deploy Vercel, export PDF (terceiros: zarazhangrui/frontend-slides @9906a34, MIT) |

## Manual do TURBOMOLE
➡️ `turbomole-pipeline/references/Turbomole_Manual_8-0.md` (manual 8.0 em Markdown, 1,6 MB, versionado aqui para vir sempre com `git pull`). **Deve ser consultado (via `grep -n`) para buscar novos métodos e resolver problemas em TURBOMOLE antes de adivinhar.**

## Manual do CRYSTAL23
➡️ `crystal-pipeline/references/CRYSTAL23_Manual.md` (User's Manual de 31/10/2023 em texto, 2 MB, com índice de seções/keywords/páginas → linha no topo). **Consultar via `grep -n` antes de adivinhar keyword ou erro do CRYSTAL.**

## Instalação (por máquina)
```bash
git clone git@github.com:robertoramosjr/skills.git ~/skills
mkdir -p ~/.claude/skills
for d in ~/skills/*/; do ln -sfn "$d" ~/.claude/skills/$(basename "$d"); done
```
CLAUDE.md global (versionado aqui em `global/CLAUDE.md`):
```bash
[ -e ~/.claude/CLAUDE.md ] && [ ! -L ~/.claude/CLAUDE.md ] && mv ~/.claude/CLAUDE.md ~/.claude/CLAUDE.md.bak
ln -sfn ~/skills/global/CLAUDE.md ~/.claude/CLAUDE.md
```
Modelos (Sonnet principal, Opus advisor/planejamento, Haiku tarefas pequenas; regra em `global/CLAUDE.md`) — requer Claude Code ≥ 2.1.293:
```bash
mkdir -p ~/.claude/agents
for f in ~/skills/global/agents/*.md; do ln -sfn "$f" ~/.claude/agents/$(basename "$f"); done
```
e em `~/.claude/settings.json`: `"model": "sonnet", "advisorModel": "opus"`.

Hooks do cofre (captura automática ao fim/compactação da sessão; ver `~/cofre/PROTOCOL.md` §6) — em `~/.claude/settings.json` de cada máquina:
```json
"hooks": {
  "SessionEnd": [{"hooks": [{"type": "command", "command": "python3 ~/cofre/tools/cofre.py capture --hook", "timeout": 30}]}],
  "PreCompact": [{"hooks": [{"type": "command", "command": "python3 ~/cofre/tools/cofre.py capture --hook", "timeout": 30}]}]
}
```
Visual Drácula (padrão de todo cluster; checklist completo em `~/cofre/02_Memory/meta/novo-cluster.md`):
```bash
bash ~/skills/global/dracula_setup.sh   # paleta OSC, prompt, ls, less, vim, git, Claude theme dark-ansi; idempotente
```
### Antigravity CLI (`agy`) — mesmas skills e mesmas regras globais (2026-11-07)
```bash
curl -fsSL -o /tmp/agy-install.sh https://antigravity.google/cli/install.sh && less /tmp/agy-install.sh && bash /tmp/agy-install.sh   # instala em ~/.local/bin/agy
mkdir -p ~/.gemini/antigravity-cli/skills
for d in ~/skills/*/; do [ -f "$d/SKILL.md" ] && ln -sfn "${d%/}" ~/.gemini/antigravity-cli/skills/$(basename "$d"); done
ln -sfn ~/skills/global/CLAUDE.md ~/.gemini/GEMINI.md     # regras globais = mesma fonte do Claude
```
Login é interativo (`agy`, abrir a URL, colar o código). Caminho global das skills verificado em 2026-11-07: `/skills` no `agy` lista as 9 a partir de `~/.gemini/antigravity-cli/skills/`.

Atualizar: `git -C ~/skills pull`. Regra de sessão (também no `~/.claude/CLAUDE.md`): `git pull` neste repo no início e commit+push no fim, como no cofre.

## Convenções
- Corpo do `SKILL.md` curto (regras duras + fluxo + mapa); detalhe em `references/`, carregado só quando o passo exige.
- Lições novas de erro real entram em `references/gotchas.md` (ou equivalente) da skill, com data.
- Estado de projeto (status, jobs, decisões em andamento) **não** entra aqui: fica no cofre (`~/cofre/02_Memory/<codigo>/<material>.md`). A skill guarda método e armadilhas; o cofre guarda "onde estamos".

Orquestrador de jobs (monitor 20 min, rondas 8/13/18 h, relatório 10 h; hub duplo: PC seg–sex 08:30–17:00, access fora; detalhes em `global/orquestrador/esquema.md`). Só no PC e na access:
```bash
# token (nunca colar no chat) + HC_PING_URL em ~/.config/orquestrador/env (modo 600)
bash ~/skills/global/orquestrador/instalar.sh     # PC: timers systemd + orq-rc.service; access: crontab
orq doctor                                         # saúde do próprio orquestrador
```
