#!/usr/bin/env bash
# Install the /mutate skill globally for Claude Code.
#
#   ./install.sh                 symlink into ${CLAUDE_CONFIG_DIR:-~/.claude}/skills/mutate
#   ./install.sh --copy          copy instead of symlink (no live updates from this repo)
#   ./install.sh --dir PATH      install into PATH/mutate instead
#   ./install.sh --force         replace an existing install (moved to mutate.bak-<time>)
#   ./install.sh --uninstall     remove the install (only if it is ours)
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/skills/mutate"
dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
mode=link force=0 uninstall=0

while [ $# -gt 0 ]; do
  case "$1" in
    --copy) mode=copy ;;
    --dir) dir="$2"; shift ;;
    --force) force=1 ;;
    --uninstall) uninstall=1 ;;
    -h|--help) sed -n '2,9p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

dest="$dir/mutate"
ours() { [ -L "$dest" ] && [ "$(readlink "$dest")" = "$src" ] || [ -f "$dest/.mutantx-install" ]; }

if [ "$uninstall" = 1 ]; then
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    ours || { echo "$dest was not installed by this script; leaving it." >&2; exit 1; }
    rm -rf "$dest"
    echo "Removed $dest"
  fi
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "python3 >= 3.8 is required" >&2; exit 1; }

mkdir -p "$dir"
if [ -e "$dest" ] || [ -L "$dest" ]; then
  if ours && [ "$mode" = link ]; then
    echo "Already installed: $dest -> $src"
    exit 0
  fi
  if ! ours && [ "$force" != 1 ]; then
    echo "$dest already exists and is not this install. Re-run with --force to replace it" >&2
    echo "(it will be moved to $dest.bak-<time>)." >&2
    exit 1
  fi
  if ours; then rm -rf "$dest"; else mv "$dest" "$dest.bak-$(date +%Y%m%d%H%M%S)"; fi
fi

if [ "$mode" = link ]; then
  ln -s "$src" "$dest"
else
  cp -R "$src" "$dest"
  touch "$dest/.mutantx-install"
fi
echo "Installed /mutate: $dest ($mode)"
echo "Data is stored in \${MUTANTX_HOME:-~/.mutantx}, never in your repositories."
