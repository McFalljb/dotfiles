# Enable Powerlevel10k instant prompt. Should stay close to the top of ~/.zshrc.
# Initialization code that may require console input (password prompts, [y/n]
# confirmations, etc.) must go above this block; everything else may go below.
if [[ -r "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh" ]]; then
  source "${XDG_CACHE_HOME:-$HOME/.cache}/p10k-instant-prompt-${(%):-%n}.zsh"
fi

# Homebrew (macOS Apple Silicon, Intel, or Linuxbrew)
if [[ -x "/opt/homebrew/bin/brew" ]]; then
  eval "$(/opt/homebrew/bin/brew shellenv)"
elif [[ -x "/usr/local/bin/brew" ]]; then
  eval "$(/usr/local/bin/brew shellenv)"
elif [[ -x "/home/linuxbrew/.linuxbrew/bin/brew" ]]; then
  eval "$(/home/linuxbrew/.linuxbrew/bin/brew shellenv)"
fi

# Zinit plugin manager
ZINIT_HOME="${XDG_DATA_HOME:-${HOME}/.local/share}/zinit/zinit.git"
if [[ ! -d "$ZINIT_HOME" ]]; then
  mkdir -p "$(dirname "$ZINIT_HOME")"
  git clone https://github.com/zdharma-continuum/zinit.git "$ZINIT_HOME"
fi
source "${ZINIT_HOME}/zinit.zsh"

# Prompt
zinit ice depth=1; zinit light romkatv/powerlevel10k

# Plugins
zinit light zsh-users/zsh-syntax-highlighting
zinit light zsh-users/zsh-history-substring-search
zinit light zsh-users/zsh-completions
zinit light zsh-users/zsh-autosuggestions
zinit light Aloxaf/fzf-tab

# Snippets
zinit snippet OMZL::git.zsh
zinit snippet OMZP::git
zinit snippet OMZP::sudo
zinit snippet OMZP::aws
zinit snippet OMZP::kubectl
zinit snippet OMZP::kubectx
zinit snippet OMZP::command-not-found
[[ -f /etc/arch-release ]] && zinit snippet OMZP::archlinux

# Completions
autoload -Uz compinit && compinit
zinit cdreplay -q

# Powerlevel10k config (`p10k configure`)
[[ -f ~/.p10k.zsh ]] && source ~/.p10k.zsh

# Keybindings
bindkey -e
bindkey '^[[A' history-substring-search-up
bindkey '^[[B' history-substring-search-down
bindkey '^[OA' history-substring-search-up
bindkey '^[OB' history-substring-search-down
bindkey '^[w' kill-region
bindkey "^[[1;5D" backward-word
bindkey "^[[1;5C" forward-word

# History
HISTSIZE=5000
HISTFILE=~/.zsh_history
SAVEHIST=$HISTSIZE
HISTDUP=erase
setopt appendhistory
setopt sharehistory
setopt hist_ignore_space
setopt hist_ignore_all_dups
setopt hist_save_no_dups
setopt hist_ignore_dups
setopt hist_find_no_dups

# Completion styling
zstyle ':completion:*' matcher-list 'm:{a-z}={A-Za-z}'
zstyle ':completion:*' list-colors "${(s.:.)LS_COLORS}"
zstyle ':completion:*' menu no
zstyle ':fzf-tab:complete:cd:*' fzf-preview 'ls --color $realpath'
zstyle ':fzf-tab:complete:__zoxide_z:*' fzf-preview 'ls --color $realpath'

# Aliases
if ls --color -d . >/dev/null 2>&1; then
  alias ls='ls --color'
  alias ll='ls -l --color'
  alias lla='ls -la --color'
else
  alias ls='ls -G'
  alias ll='ls -lG'
  alias lla='ls -laG'
fi
alias vi='vim'
alias c='clear'
alias k='kubectl'
alias kc='kubectx'
[[ -x "/Applications/Tailscale.app/Contents/MacOS/Tailscale" ]] && \
  alias tailscale="/Applications/Tailscale.app/Contents/MacOS/Tailscale"

# Shell integrations (guarded so fresh machines don't error)
command -v fzf >/dev/null 2>&1 && eval "$(fzf --zsh)"
command -v zoxide >/dev/null 2>&1 && eval "$(zoxide init --cmd cd zsh)"

# Language toolchains & PATH
export EDITOR="${EDITOR:-vim}"
export NIXPKGS_ALLOW_UNFREE=1
export NIXPKGS_ALLOW_INSECURE=1
[[ -z "${TERM:-}" || "$TERM" == "dumb" ]] && export TERM=xterm-256color

export PYENV_ROOT="$HOME/.pyenv"
[[ -d "$PYENV_ROOT/bin" ]] && export PATH="$PYENV_ROOT/bin:$PATH"
command -v pyenv >/dev/null 2>&1 && eval "$(pyenv init -)"

[[ -d "/usr/local/opt/grep/libexec/gnubin" ]] && export PATH="/usr/local/opt/grep/libexec/gnubin:$PATH"
[[ -d "/usr/local/go/bin" ]] && export PATH="$PATH:/usr/local/go/bin"
if command -v go >/dev/null 2>&1; then
  export PATH="$PATH:$(go env GOPATH)/bin"
fi
[[ -d "$HOME/.opencode/bin" ]] && export PATH="$HOME/.opencode/bin:$PATH"
[[ -d "$HOME/.local/bin" ]] && export PATH="$HOME/.local/bin:$PATH"

# Google Cloud SDK (Downloads install or Homebrew cask)
for _gcloud_dir in \
  "$HOME/Downloads/google-cloud-sdk" \
  "/opt/homebrew/share/google-cloud-sdk" \
  "/usr/local/share/google-cloud-sdk"; do
  if [[ -f "$_gcloud_dir/path.zsh.inc" ]]; then
    source "$_gcloud_dir/path.zsh.inc"
    [[ -f "$_gcloud_dir/completion.zsh.inc" ]] && source "$_gcloud_dir/completion.zsh.inc"
    break
  fi
done
unset _gcloud_dir

# Machine-local overrides (work aliases, project SDKs, etc. — never committed)
[[ -f "$HOME/.zshrc.local" ]] && source "$HOME/.zshrc.local"
