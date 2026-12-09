#!/usr/bin/env bash
# install.sh — Set up the oral-ppt Python environment, prebuilt 1,761-deck index, and agent skill links.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DATA_URL="${ORAL_PPT_DATA_URL:-https://github.com/zhangkaiyuan007/oral-ppt/releases/latest/download/oral-db.tar.gz}"

LINK_SKILLS=1
DOWNLOAD_DATA=1
FORCE_DATA=0
INSTALL_CODEX=0

usage() {
  cat <<'EOF'
Usage: ./install.sh [options]

Options:
  --no-link       Do not create symlinks in ~/.agents/skills or ~/.claude/skills
  --codex         Also link into ~/.codex/skills/oral-ppt (auto-enabled if ~/.codex exists)
  --skip-data     Skip downloading the prebuilt oral.db + embedding index
  --force-data    Re-download oral.db + embedding index even if already present
  -h, --help      Show this help message
EOF
}

while [ $# -gt 0 ]; do
  case "$1" in
    --no-link) LINK_SKILLS=0 ;;
    --codex) INSTALL_CODEX=1 ;;
    --skip-data) DOWNLOAD_DATA=0 ;;
    --force-data) FORCE_DATA=1 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown option: $1" >&2; usage >&2; exit 1 ;;
  esac
  shift
done

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m  ✓\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m  !\033[0m %s\n' "$*"; }

# 1. Python environment
info "Setting up Python virtual environment in $ROOT/.venv"
if command -v uv >/dev/null 2>&1; then
  if [ ! -x "$ROOT/.venv/bin/python" ]; then
    uv venv "$ROOT/.venv"
  fi
  uv pip install --python "$ROOT/.venv/bin/python" -r "$ROOT/requirements.txt"
else
  if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 (>= 3.10) is required." >&2
    exit 1
  fi
  if [ ! -x "$ROOT/.venv/bin/python" ]; then
    python3 -m venv "$ROOT/.venv"
  fi
  "$ROOT/.venv/bin/pip" install --upgrade pip -q
  "$ROOT/.venv/bin/pip" install -r "$ROOT/requirements.txt"
fi
ok "Python dependencies installed"

# 2. Prebuilt database & embeddings
if [ "$DOWNLOAD_DATA" -eq 1 ]; then
  if [ "$FORCE_DATA" -eq 1 ] || [ ! -f "$ROOT/data/oral.db" ] || [ ! -f "$ROOT/data/emb/segments.npy" ]; then
    info "Downloading prebuilt oral-talks search index (~103 MB) from GitHub Releases"
    mkdir -p "$ROOT/data"
    TMP_TAR="$(mktemp "${TMPDIR:-/tmp}/oral-db.XXXXXX.tar.gz")"
    trap 'rm -f "$TMP_TAR"' EXIT
    if command -v curl >/dev/null 2>&1; then
      curl -fL --progress-bar "$DATA_URL" -o "$TMP_TAR"
    elif command -v wget >/dev/null 2>&1; then
      wget -q --show-progress "$DATA_URL" -O "$TMP_TAR"
    else
      echo "Error: curl or wget is required to download $DATA_URL" >&2
      exit 1
    fi
    tar -xzf "$TMP_TAR" -C "$ROOT/data"
    rm -f "$TMP_TAR"
    trap - EXIT
    ok "Extracted data/oral.db and data/emb/"
  else
    ok "Prebuilt index already present at data/oral.db (use --force-data to re-download)"
  fi
fi

# 3. Record root path for skill resolution
mkdir -p "${HOME}/.config/oral-ppt"
printf '%s\n' "$ROOT" > "${HOME}/.config/oral-ppt/root"

# 4. Link skill into agent directories
link_skill() {
  local dest="$1"
  local parent
  parent="$(dirname "$dest")"
  mkdir -p "$parent"
  if [ -L "$dest" ]; then
    rm -f "$dest"
  elif [ -d "$dest" ]; then
    if [ -f "$dest/SKILL.md" ]; then
      rm -rf "$dest"
    else
      warn "Skipping $dest (existing non-skill directory)"
      return
    fi
  fi
  ln -s "$ROOT/skills/oral-ppt" "$dest"
  ok "Linked $dest -> $ROOT/skills/oral-ppt"
}

if [ "$LINK_SKILLS" -eq 1 ]; then
  info "Linking oral-ppt skill for coding agents"
  link_skill "${HOME}/.agents/skills/oral-ppt"
  link_skill "${HOME}/.claude/skills/oral-ppt"
  if [ "$INSTALL_CODEX" -eq 1 ] || [ -d "${HOME}/.codex" ]; then
    link_skill "${HOME}/.codex/skills/oral-ppt"
  fi
  if [ -d "${HOME}/.local/bin" ]; then
    ln -sf "$ROOT/bin/otk" "${HOME}/.local/bin/otk"
    ok "Linked ${HOME}/.local/bin/otk -> $ROOT/bin/otk"
  fi
fi

# 5. System dependency check
info "Checking system tools for slide rendering & PDF cropping"
MISSING=0
if command -v pdftoppm >/dev/null 2>&1 && command -v pdftotext >/dev/null 2>&1 && command -v pdftohtml >/dev/null 2>&1; then
  ok "Poppler utilities found (pdftoppm, pdftotext, pdftohtml)"
else
  warn "Poppler utilities missing (needed to crop paper PDFs & render pages)."
  warn "  Ubuntu/Debian: sudo apt install poppler-utils"
  warn "  macOS:         brew install poppler"
  warn "  Arch Linux:    sudo pacman -S poppler"
  MISSING=1
fi

if command -v ffmpeg >/dev/null 2>&1; then
  ok "FFmpeg found"
else
  warn "FFmpeg missing (optional; needed for video poster frames & YouTube talks)."
  warn "  Ubuntu/Debian: sudo apt install ffmpeg   |   macOS: brew install ffmpeg"
fi

HAS_RENDERER=0
for x2t_path in \
  "${OTK_X2T:-}" \
  "$(command -v x2t 2>/dev/null || true)" \
  "/opt/onlyoffice/desktopeditors/converter/x2t" \
  "/snap/onlyoffice-desktopeditors/current/opt/onlyoffice/desktopeditors/converter/x2t" \
  "/var/lib/flatpak/app/org.onlyoffice.desktopeditors/current/active/files/bin/desktopeditors/converter/x2t" \
  "/Applications/ONLYOFFICE.app/Contents/MacOS/x2t" \
  "/Applications/ONLYOFFICE.app/Contents/Resources/converter/x2t"; do
  if [ -n "$x2t_path" ] && [ -x "$x2t_path" ]; then
    ok "PPTX renderer: OnlyOffice x2t ($x2t_path)"
    HAS_RENDERER=1
    break
  fi
done

if [ "$HAS_RENDERER" -eq 0 ]; then
  for lo_path in \
    "${OTK_SOFFICE:-}" \
    "$(command -v soffice 2>/dev/null || true)" \
    "$(command -v libreoffice 2>/dev/null || true)" \
    "/Applications/LibreOffice.app/Contents/MacOS/soffice"; do
    if [ -n "$lo_path" ] && [ -x "$lo_path" ]; then
      ok "PPTX renderer: LibreOffice ($lo_path)"
      HAS_RENDERER=1
      break
    fi
  done
fi

if [ "$HAS_RENDERER" -eq 0 ]; then
  warn "No PPTX-to-PDF renderer found (needed for 'otk deck render' & 'otk deck gate')."
  warn "  Install OnlyOffice Desktop Editors (recommended) or LibreOffice:"
  warn "  Ubuntu/Debian: sudo apt install libreoffice   (or install onlyoffice-desktopeditors)"
  warn "  macOS:         brew install --cask onlyoffice (or brew install --cask libreoffice)"
  MISSING=1
fi

# 6. Verify index
if [ -f "$ROOT/data/oral.db" ]; then
  info "Verifying database"
  SUMMARY="$("$ROOT/bin/otk" stats | tail -n 1)"
  ok "$SUMMARY"
fi

echo ""
info "Installation complete!"
if [ "$MISSING" -eq 1 ]; then
  echo "Install any missing system tools noted above before running 'otk deck render' / 'otk deck all'."
fi
