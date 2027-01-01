#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT"

if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found; installing via official installer..."
  curl -LsSf https://astral.sh/uv/install.sh | sh
  export PATH="$HOME/.local/bin:$PATH"
  if ! command -v uv >/dev/null 2>&1; then
    echo "Error: uv installation failed. Install manually: https://docs.astral.sh/uv/" >&2
    exit 1
  fi
fi

# Shared core + dev. midi2xml and xml2ly need no extra Python deps beyond the
# core (midi2xml drives the external MuseScore CLI). audio2midi runs MuScriptor
# externally via uvx; for YouTube URL downloads use: uv sync --extra audio
# sheet2xml runs homr externally via uvx; for PDF page rasterization use:
# uv sync --extra sheet
uv sync --extra dev

if [[ ! -f .env ]]; then
  cp .env.example .env
  echo "Created .env from .env.example - set MSCORE_BIN there if MuseScore is not on PATH."
fi

echo ""
echo "Setup complete."
echo "  1. Put input files in sheet/<Piece>/ (e.g. sheet/My Song/My Song.mid)"
echo "  2. Run a stage or wrapper, e.g.: uv run sheet2ly \"My Song\", uv run audio2ly \"My Song\", uv run audio2midi \"My Song\", uv run midi2xml \"My Song\", uv run sheet2xml \"My Song\", uv run xml2ly \"My Song\", or uv run ly2audio \"My Song\""

