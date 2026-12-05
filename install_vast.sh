#!/usr/bin/env bash
# TPE H3 Toolkit installer for a vast.ai (or any Linux) ComfyUI instance.
#
#   1. Upload ComfyUI-TPE-H3-Toolkit.zip and this script to the instance (e.g. /workspace).
#   2. In a terminal:   bash install_vast.sh
#   3. Restart ComfyUI and reload the browser tab.
#
# Safe to run again: it updates what is already there.
# Override the guesses with COMFYUI_DIR=/path/to/ComfyUI and COMFYUI_PYTHON=/path/to/python.
set -uo pipefail

say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33m!! %s\033[0m\n' "$*"; }

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# ── Find ComfyUI and its Python ─────────────────────────────────────────────
COMFY="${COMFYUI_DIR:-}"
if [ -z "$COMFY" ]; then
  for d in /workspace/ComfyUI /opt/workspace-internal/ComfyUI /workspace/comfyui /ComfyUI "$HOME/ComfyUI"; do
    if [ -f "$d/main.py" ]; then COMFY="$d"; break; fi
  done
fi
if [ -z "$COMFY" ] || [ ! -f "$COMFY/main.py" ]; then
  warn "Could not find ComfyUI. Run again with COMFYUI_DIR=/path/to/ComfyUI bash install_vast.sh"; exit 1
fi
PY="${COMFYUI_PYTHON:-}"
if [ -z "$PY" ]; then
  for p in /venv/main/bin/python "$COMFY/venv/bin/python" "$COMFY/.venv/bin/python" "$(command -v python3)"; do
    if [ -x "$p" ]; then PY="$p"; break; fi
  done
fi
say "ComfyUI: $COMFY"
say "Python:  $PY ($("$PY" --version 2>&1))"
NODES="$COMFY/custom_nodes"
MODELS="$COMFY/models"

# ── 1. The toolkit itself ─────────────────────────────────────────────────────
say "Installing ComfyUI-TPE-H3-Toolkit"
TARGET="$NODES/ComfyUI-TPE-H3-Toolkit"
same_dir() { [ -d "$2" ] && [ "$(cd "$1" && pwd -P)" = "$(cd "$2" && pwd -P)" ]; }
if same_dir "$HERE" "$TARGET"; then
  echo "running from $TARGET - already in place"
elif [ -f "$HERE/ComfyUI-TPE-H3-Toolkit.zip" ]; then
  rm -rf "$NODES/ComfyUI-TPE-H3-Toolkit"
  "$PY" - "$HERE/ComfyUI-TPE-H3-Toolkit.zip" "$NODES" <<'PYEOF'
import sys, zipfile
zipfile.ZipFile(sys.argv[1]).extractall(sys.argv[2])
PYEOF
  echo "unpacked into $NODES/ComfyUI-TPE-H3-Toolkit"
elif [ -d "$HERE/tpe_h3" ]; then
  rm -rf "$NODES/ComfyUI-TPE-H3-Toolkit" && cp -r "$HERE" "$NODES/ComfyUI-TPE-H3-Toolkit"
  echo "copied into $NODES/ComfyUI-TPE-H3-Toolkit"
elif [ -d "$NODES/ComfyUI-TPE-H3-Toolkit" ]; then
  echo "already in place"
else
  warn "ComfyUI-TPE-H3-Toolkit.zip not found next to this script - upload it and run again."; exit 1
fi

# ── 2. Face tracking for Face Refine (Carasibana/ComfyUI-H3-FaceRefine) ─────────────────
say "Installing ComfyUI-H3-FaceRefine (face tracking for Face Refine)"
if [ -d "$NODES/ComfyUI-H3-FaceRefine/.git" ]; then
  git -C "$NODES/ComfyUI-H3-FaceRefine" pull --ff-only || warn "could not update ComfyUI-H3-FaceRefine (kept the current copy)"
else
  git clone --depth 1 https://github.com/Carasibana/ComfyUI-H3-FaceRefine.git "$NODES/ComfyUI-H3-FaceRefine" \
    || warn "could not clone ComfyUI-H3-FaceRefine - Face Refine will report that it is missing"
fi

say "Python packages for face tracking"
# ultralytics 8.3.41/42/45/46 were the poisoned releases of Dec 2024 - never install those.
"$PY" -m pip install --quiet "ultralytics!=8.3.41,!=8.3.42,!=8.3.45,!=8.3.46" scipy "scenedetect>=0.7" \
  || warn "pip install of ultralytics/scipy/scenedetect failed - Face Refine will not be able to track faces"
# insightface is only needed for Face Refine's "Same person throughout" (crowds). It is opt-in because it
# can need a compiler and pulls extra packages:  TPE_INSTALL_INSIGHTFACE=1 bash install_vast.sh
if [ "${TPE_INSTALL_INSIGHTFACE:-0}" = "1" ]; then
  "$PY" -m pip install --quiet insightface \
    || warn "insightface did not install - 'Same person throughout' will fall back to position tracking"
fi

# ── 3. The face detector ───────────────────────────────────────────────────────
say "Face detector (face_yolov8m.pt)"
mkdir -p "$MODELS/ultralytics/bbox"
DET="$MODELS/ultralytics/bbox/face_yolov8m.pt"
if [ -s "$DET" ]; then
  echo "already downloaded"
else
  URL="https://huggingface.co/Bingsu/adetailer/resolve/main/face_yolov8m.pt"
  if command -v wget >/dev/null 2>&1; then wget -q -O "$DET.part" "$URL"; else curl -fsSL -o "$DET.part" "$URL"; fi \
    && mv "$DET.part" "$DET" && echo "saved to $DET" \
    || { rm -f "$DET.part"; warn "download failed - get face_yolov8m.pt from $URL into $MODELS/ultralytics/bbox/"; }
fi

# ── 4. CivitAI key hint ─────────────────────────────────────────────────────────
say "CivitAI API key"
if [ -n "${CIVITAI_TOKEN:-}${CIVITAI_API_KEY:-}" ]; then
  echo "found in the environment - the CivitAI LoRA Fetch node will use it"
else
  echo "Not set. Either click 'Set CivitAI API key' on the node (saved on this instance only),"
  echo "or add CIVITAI_TOKEN=<your key> to your vast.ai template's environment so every new instance has it."
fi

# ── 5. The workflow, into ComfyUI's Workflows list ───────────────────────────────
say "Workflow"
WF_DIR="$COMFY/user/default/workflows"
mkdir -p "$WF_DIR"
for src in "$TARGET"/workflows/*.json; do
  [ -f "$src" ] || continue
  dest="$WF_DIR/$(basename "$src")"
  if [ -f "$dest" ] && cmp -s "$src" "$dest"; then
    echo "$(basename "$src") - already up to date"
    continue
  fi
  if [ -f "$dest" ]; then  # keep any edits saved under the same name
    keep="${dest%.json} (before update $(date +%Y-%m-%d_%H%M)).json"
    mv "$dest" "$keep" && echo "your previous copy was kept as: $(basename "$keep")"
  fi
  cp "$src" "$dest" && echo "$(basename "$src") - added to the Workflows list"
done

say "Done. Restart ComfyUI, then reload the browser tab."
echo "On vast.ai: Instance Portal -> ComfyUI -> restart, or:  supervisorctl restart comfyui"
