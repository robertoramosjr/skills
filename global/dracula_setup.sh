#!/usr/bin/env bash
# dracula_setup.sh: visual Drácula no terminal de um cluster (padrão de todo cluster novo; cofre [[novo-cluster]]).
# Idempotente: rodar de novo só atualiza. Uso: bash ~/skills/global/dracula_setup.sh
#
# Ideia: as 16 cores ANSI do terminal viram a paleta Drácula (OSC 4/10/11/12, igual aos temas oficiais);
# prompt, ls, less/man, vim, git e o Claude Code (tema dark-ansi) usam só cores ANSI e seguem a paleta.
# Se o emulador ignorar OSC: ativar o tema Drácula nele (VS Code: extensão "Dracula Theme Official").
# Desligar só a troca de paleta: export DRACULA_NO_OSC=1 antes do .bashrc (ou no topo dele).
set -euo pipefail

CFG="$HOME/.config/dracula"
mkdir -p "$CFG"

cat > "$CFG/dracula.bash" <<'EOF'
# Drácula para bash (gerado por ~/skills/global/dracula_setup.sh; não editar aqui)
case $- in *i*) ;; *) return ;; esac          # só shell interativo (não quebra scp/rsync/sbatch)

# 1) Paleta do terminal: só com saída em TTY e terminal "de verdade"
if [ -t 1 ] && [ -z "${DRACULA_NO_OSC:-}" ] && [ "${TERM:-dumb}" != dumb ] && [ "${TERM_PROGRAM:-}" != tmux ]; then
  __dr_pal=(21222c ff5555 50fa7b f1fa8c bd93f9 ff79c6 8be9fd f8f8f2
            6272a4 ff6e6e 69ff94 ffffa5 d6acff ff92df a4ffff ffffff)
  for __i in "${!__dr_pal[@]}"; do printf '\033]4;%d;#%s\007' "$__i" "${__dr_pal[$__i]}"; done
  printf '\033]10;#f8f8f2\007\033]11;#282a36\007\033]12;#f8f8f2\007'   # fg, bg, cursor
  unset __dr_pal __i
fi

# 2) Prompt: (env) user@host ~/dir (branch)   /   ❯   (vermelho se o último comando falhou)
__dr_git() { local b; b=$(git symbolic-ref --short HEAD 2>/dev/null || git rev-parse --short HEAD 2>/dev/null) || return; printf ' (%s)' "$b"; }
__dr_prompt() {
  local rc=$? env=""
  [ -n "${CONDA_DEFAULT_ENV:-}" ] && env="\[\e[90m\](${CONDA_DEFAULT_ENV}) "
  local arrow="\[\e[36m\]"; [ $rc -ne 0 ] && arrow="\[\e[31m\]"
  PS1="${env}\[\e[1;32m\]\u@\h \[\e[1;34m\]\w\[\e[0;35m\]\$(__dr_git)\[\e[0m\]\n${arrow}❯\[\e[0m\] "
}
case ";${PROMPT_COMMAND:-};" in *";__dr_prompt;"*) ;; *) PROMPT_COMMAND="__dr_prompt${PROMPT_COMMAND:+;$PROMPT_COMMAND}" ;; esac

# 3) ls: pasta roxa, link ciano, executável verde, compactado vermelho, imagem rosa, órfão em destaque
export LS_COLORS='rs=0:di=1;34:ln=36:mh=0:pi=33:so=35:do=35:bd=33;1:cd=33;1:or=31;1:mi=31;1:su=37;41:sg=30;43:ca=30;41:tw=30;42:ow=34;42:st=37;44:ex=1;32:*.tar=31:*.tgz=31:*.gz=31:*.bz2=31:*.xz=31:*.zst=31:*.zip=31:*.7z=31:*.png=35:*.jpg=35:*.jpeg=35:*.eps=35:*.pdf=35:*.svg=35:*.gif=35:*.out=33:*.log=90:*.err=31:*.sh=32:*.py=32:*.md=37:*.tex=37'
alias ls='ls --color=auto' grep='grep --color=auto'
diff --color=auto /dev/null /dev/null >/dev/null 2>&1 && alias diff='diff --color=auto'   # diffutils < 3.4 não tem

# 4) less/man coloridos
export LESS="${LESS:--R}"
export LESS_TERMCAP_mb=$'\e[1;31m' LESS_TERMCAP_md=$'\e[1;35m' LESS_TERMCAP_me=$'\e[0m' \
       LESS_TERMCAP_so=$'\e[30;43m' LESS_TERMCAP_se=$'\e[0m' LESS_TERMCAP_us=$'\e[4;32m' LESS_TERMCAP_ue=$'\e[0m'
EOF

# .bashrc: bloco marcado (substitui se já existir)
BRC="$HOME/.bashrc"; touch "$BRC"
sed -i '/^# >>> dracula >>>$/,/^# <<< dracula <<<$/d' "$BRC"
cat >> "$BRC" <<'EOF'
# >>> dracula >>>
[ -f "$HOME/.config/dracula/dracula.bash" ] && . "$HOME/.config/dracula/dracula.bash"
# <<< dracula <<<
EOF

# vim: fundo escuro + sintaxe (cores ANSI = paleta Drácula); só acrescenta bloco marcado
VRC="$HOME/.vimrc"; touch "$VRC"
sed -i '/^" >>> dracula >>>$/,/^" <<< dracula <<<$/d' "$VRC"
cat >> "$VRC" <<'EOF'
" >>> dracula >>>
set background=dark
syntax on
set t_Co=16
" <<< dracula <<<
EOF

# git colorido; conda sem "(base)" duplicado (o prompt já mostra o env)
command -v git >/dev/null && git config --global color.ui auto || true
command -v conda >/dev/null && conda config --set changeps1 false >/dev/null 2>&1 || true

# Claude Code: tema que usa a paleta ANSI do terminal
python3 - <<'EOF'
import json, os
p = os.path.expanduser("~/.claude/settings.json")
os.makedirs(os.path.dirname(p), exist_ok=True)
s = json.load(open(p)) if os.path.exists(p) else {}
s["theme"] = "dark-ansi"
json.dump(s, open(p, "w"), indent=2)
EOF

echo "Drácula instalado. Abrir terminal novo (ou: source ~/.bashrc)."
