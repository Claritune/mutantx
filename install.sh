#!/usr/bin/env bash
# Install MutantX for local development as a skills-dir plugin: one folder, `mutantx`,
# linked to this repo, so edits apply in the next session. Claude Code loads it as
# mutantx@skills-dir and the skill runs as /mutantx:mutate.
#
# To use MutantX without a clone, install it from the marketplace instead:
#   /plugin install mutantx --marketplace BigRomanov/mutantx
#
#   ./install.sh                 symlink this repo to ${CLAUDE_CONFIG_DIR:-~/.claude}/skills/mutantx
#   ./install.sh --dir PATH      use PATH instead of the skills dir
#   ./install.sh --force         replace an existing mutantx folder (moved to mutantx.bak-<time>)
#   ./install.sh --uninstall     remove the link (only if it points at this repo)
set -euo pipefail

src="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
dir="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/skills"
force=0 uninstall=0

while [ $# -gt 0 ]; do
  case "$1" in
    --dir) dir="$2"; shift ;;
    --force) force=1 ;;
    --uninstall) uninstall=1 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
  shift
done

dest="$dir/mutantx"
ours() { [ -L "$1" ] && case "$(readlink "$1")" in "$src"|"$src/skills/mutate") true ;; *) false ;; esac; }

# The previous installer linked the bare skill as skills/mutate; remove that link so /mutate isn't loaded twice.
if ours "$dir/mutate"; then rm "$dir/mutate"; echo "Removed old link $dir/mutate"; fi

if [ "$uninstall" = 1 ]; then
  if [ -e "$dest" ] || [ -L "$dest" ]; then
    ours "$dest" || { echo "$dest does not point at this repo; leaving it." >&2; exit 1; }
    rm "$dest"
    echo "Removed $dest"
  fi
  exit 0
fi

command -v python3 >/dev/null || { echo "python3 is required" >&2; exit 1; }
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "python3 >= 3.8 is required" >&2; exit 1; }

mkdir -p "$dir"
if [ -e "$dest" ] || [ -L "$dest" ]; then
  if ours "$dest"; then echo "Already installed: $dest -> $src"; exit 0; fi
  if [ "$force" != 1 ]; then
    echo "$dest already exists and is not this repo. Re-run with --force to replace it" >&2
    echo "(it will be moved to $dest.bak-<time>)." >&2
    exit 1
  fi
  mv "$dest" "$dest.bak-$(date +%Y%m%d%H%M%S)"
fi
ln -s "$src" "$dest"
echo "Installed MutantX plugin: $dest -> $src"
echo "Start a new Claude Code session, then run /mutantx:mutate."
echo "Data is stored in \${MUTANTX_HOME:-~/.mutantx}, never in your repositories."
