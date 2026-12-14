#!/usr/bin/env bash
set -euo pipefail

# Install native Linux GTK3+Cairo desktop pet widget (single-instance, zero pip deps)
# Usage:
#   ./widgets/linux/install-linux-widget.sh [--autostart] [--launch]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "${SCRIPT_DIR}/../.." && pwd)"
TARGET_PY="${SCRIPT_DIR}/ward_widget.py"
BIN_DIR="${HOME}/.local/bin"
LAUNCHER="${BIN_DIR}/wnk-ward-widget"
AUTOSTART_DIR="${HOME}/.config/autostart"
DESKTOP_FILE="${AUTOSTART_DIR}/workstation-net-kit-ward.desktop"

AUTOSTART=0
LAUNCH=0
PREVIEW=0
for arg in "$@"; do
  case "$arg" in
    --autostart) AUTOSTART=1 ;;
    --launch) LAUNCH=1 ;;
    --side-by-side) PREVIEW=1 ;;
    -h|--help)
      echo "Usage: $0 [--autostart] [--launch] | --side-by-side"
      exit 0
      ;;
    *)
      echo "Unknown option: $arg" >&2
      exit 2
      ;;
  esac
done

build_surface() {
  if [ -f "$REPO_DIR/widgets/surface/build.py" ]; then
    /usr/bin/python3 -B "$REPO_DIR/widgets/surface/build.py" "$SCRIPT_DIR"
  fi
}

if [ "$PREVIEW" = 1 ]; then
  if [ "$AUTOSTART" = 1 ] || [ "$LAUNCH" = 1 ]; then
    echo "Start a side-by-side preview manually, without autostart." >&2
    exit 2
  fi
  umask 077
  preview="$REPO_DIR/app"
  mkdir -m 700 "$preview"  # never replace an earlier preview
  build_surface
  /usr/bin/python3 -B "$REPO_DIR/tests/preview_widget.py" --compare "$preview/Practice.html"
  cat > "$preview/WardPreview" <<'LAUNCHER'
#!/usr/bin/env bash
set -eu
base="$(cd "$(dirname "$0")/.." && pwd -P)"
exec /usr/bin/python3 -B "$base/widgets/linux/ward_widget.py" --side-by-side
LAUNCHER
  chmod 700 "$preview/WardPreview"
  echo "[ok] Independent preview: $preview/WardPreview"
  exit 0
fi

build_surface
chmod +x "${TARGET_PY}"
mkdir -p "${BIN_DIR}"
cat > "${LAUNCHER}" <<EOF
#!/usr/bin/env bash
export WNK_REPO_DIR="${REPO_DIR}"
exec /usr/bin/python3 -B "${TARGET_PY}" "\$@"
EOF
chmod +x "${LAUNCHER}"
echo "[ok] Installed launcher: ${LAUNCHER}"

if [ "${AUTOSTART}" -eq 1 ]; then
  mkdir -p "${AUTOSTART_DIR}"
  cat > "${DESKTOP_FILE}" <<EOF
[Desktop Entry]
Type=Application
Name=workstation-net-kit WardWidget
Comment=Floating desktop pet & split-proxy anti-leak monitor
Exec=${LAUNCHER}
Terminal=false
X-GNOME-Autostart-enabled=true
EOF
  echo "[ok] Installed XDG autostart entry: ${DESKTOP_FILE}"
fi

if [ "${LAUNCH}" -eq 1 ]; then
  if [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ]; then
    nohup "${LAUNCHER}" >/dev/null 2>&1 &
    echo "[ok] Launched WardWidget (single-instance guarded)."
  else
    echo "[warn] No DISPLAY/WAYLAND_DISPLAY in current shell; launch skipped (autostart will start it on desktop login)."
  fi
fi
