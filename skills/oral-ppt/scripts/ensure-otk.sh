#!/usr/bin/env bash
# Resolve (or bootstrap) the oral-ppt toolkit root for agents.
# Usage:
#   eval "$(bash /path/to/skills/oral-ppt/scripts/ensure-otk.sh)"
#   bash /path/to/skills/oral-ppt/scripts/ensure-otk.sh --install
set -euo pipefail

REPO_URL="${ORAL_PPT_REPO_URL:-https://github.com/zhangkaiyuan007/oral-ppt.git}"
SCRIPT_REAL="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "${BASH_SOURCE[0]}")"
SKILL_DIR="$(cd "$(dirname "$SCRIPT_REAL")/.." && pwd)"
CANDIDATE_FROM_SKILL="$(cd "$SKILL_DIR/../.." 2>/dev/null && pwd || true)"

find_root() {
  if [ -n "${ORAL_PPT_HOME:-}" ] && [ -x "${ORAL_PPT_HOME}/bin/otk" ]; then
    echo "${ORAL_PPT_HOME}"
    return 0
  fi
  if [ -n "${ORAL_PPT_ROOT:-}" ] && [ -x "${ORAL_PPT_ROOT}/bin/otk" ]; then
    echo "${ORAL_PPT_ROOT}"
    return 0
  fi
  if [ -n "$CANDIDATE_FROM_SKILL" ] && [ -x "$CANDIDATE_FROM_SKILL/bin/otk" ] && [ -d "$CANDIDATE_FROM_SKILL/otk" ]; then
    echo "$CANDIDATE_FROM_SKILL"
    return 0
  fi
  if [ -f "${HOME}/.config/oral-ppt/root" ]; then
    local cfg
    cfg="$(cat "${HOME}/.config/oral-ppt/root" | tr -d '\r\n')"
    if [ -n "$cfg" ] && [ -x "$cfg/bin/otk" ]; then
      echo "$cfg"
      return 0
    fi
  fi
  for d in "${HOME}/.local/share/oral-ppt" "${HOME}/oral-ppt" "${HOME}/Projects/oral-ppt" "${HOME}/Projects/oral-talks"; do
    if [ -x "$d/bin/otk" ] && [ -d "$d/otk" ]; then
      echo "$d"
      return 0
    fi
  done
  return 1
}

if ROOT="$(find_root)"; then
  if [ "${1:-}" = "--install" ] && { [ ! -x "$ROOT/.venv/bin/python" ] || [ ! -f "$ROOT/data/oral.db" ]; }; then
    (cd "$ROOT" && bash ./install.sh --no-link >&2)
  fi
  printf 'export ORAL_PPT_ROOT=%q\n' "$ROOT"
  printf 'export OTK=%q\n' "$ROOT/bin/otk"
  exit 0
fi

if [ "${1:-}" = "--install" ]; then
  TARGET="${ORAL_PPT_HOME:-${HOME}/.local/share/oral-ppt}"
  echo "[oral-ppt] Toolkit not found locally; bootstrapping into $TARGET ..." >&2
  mkdir -p "$(dirname "$TARGET")"
  if [ ! -d "$TARGET/.git" ]; then
    git clone "$REPO_URL" "$TARGET" >&2
  fi
  (cd "$TARGET" && bash ./install.sh --no-link >&2)
  printf 'export ORAL_PPT_ROOT=%q\n' "$TARGET"
  printf 'export OTK=%q\n' "$TARGET/bin/otk"
  exit 0
fi

echo "oral-ppt toolkit not installed yet. Run:" >&2
echo "  bash \"$SKILL_DIR/scripts/ensure-otk.sh\" --install" >&2
exit 1
