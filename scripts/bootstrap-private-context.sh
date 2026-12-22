#!/usr/bin/env bash
set -euo pipefail
root="${SELF_SOURCE_REPO-$HOME/Repos/self-source}"
remote="${1:-${SELF_SOURCE_REMOTE:-}}"
if [[ "$remote" == --help || "$remote" == -h ]]; then
  echo 'Usage: bootstrap-private-context.sh [approved-private-remote]'
  exit 0
fi
[[ -n "$root" ]] || exit 2
if [[ ! -e "$root" && -n "$remote" ]]; then
  git clone --quiet -- "$remote" "$root"
fi
script_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export SELF_SOURCE_REPO="$root"
exec uv run --script "$script_dir/../skills/private-context-bootstrap/scripts/check_context.py"
