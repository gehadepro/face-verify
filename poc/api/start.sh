#!/usr/bin/env bash
# One-command start for GitHub Codespaces (or any Linux machine):  bash start.sh
#  - makes its own Python 3.12 environment (.venv) the first time, then installs the Python packages
#    and downloads the face models (only what is missing)
#  - creates .env with random keys the first time; later starts reuse them, so the keys stay the same
#  - makes port 8000 public in Codespaces and prints the links to share
#  - starts the API, with the tester page at /
# .env is git-ignored: the keys never go to GitHub.
set -euo pipefail
cd "$(dirname "$0")"
PORT=8000

if curl -s -m 3 "http://localhost:${PORT}/health" >/dev/null 2>&1; then
  echo "The server is already running on port ${PORT} (started automatically). Log: /tmp/face-server.log"
  [ -n "${CODESPACE_NAME:-}" ] && echo "Tester page: https://${CODESPACE_NAME}-${PORT}.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}/"
  exit 0
fi

# Own Python 3.12 environment (.venv, git-ignored), made once with uv: PaddleOCR has no packages for the newest
# Python versions, and this way the server doesn't depend on which Python the Codespaces image ships.
if [ ! -x .venv/bin/python ]; then
  echo "== Creating the Python 3.12 environment (.venv), only the first time"
  python3 -m pip install -q uv
  python3 -m uv venv --seed -p 3.12 .venv
fi
export PATH="$PWD/.venv/bin:$PATH"
echo "== Python: $(python --version)"

echo "== Installing packages (fast when already installed)"
pip install -q -r requirements.txt
echo "== ID card reader (PaddleOCR; optional: the face check works without it)"
if ! python -c "import paddleocr" >/dev/null 2>&1; then
  pip install -q -r requirements-id.txt || echo "   Could not install the ID reader; the face check still works"
fi
# PaddleOCR brings its own older OpenCV (opencv-contrib-python 4.10), which then replaces ours. PaddleOCR refuses to
# start if that package is removed, so it stays installed and our OpenCV is written back over its files: the face
# check keeps the version it was benchmarked with (4.14 or later).
if ! python -c "import cv2, sys; v = cv2.__version__.split('.'); sys.exit(0 if (int(v[0]), int(v[1])) >= (4, 14) else 1)" >/dev/null 2>&1; then
  pip install -q --force-reinstall --no-deps "opencv-python-headless>=4.14,<5"
fi
python -c "import cv2; print('   OpenCV', cv2.__version__)"

echo "== Face models"
python scripts/download_models.py models

if [ ! -f .env ]; then
  echo "== Creating .env with new random keys (kept for later starts)"
  python - <<'EOF'
import secrets
from cryptography.fernet import Fernet
lines = [
    f"EVIDENCE_KEY={Fernet.generate_key().decode()}",
    f"FINGERPRINT_SECRET={secrets.token_urlsafe(48)}",
    f"API_KEY={secrets.token_urlsafe(24)}",
    f"REVIEWER_KEY={secrets.token_urlsafe(24)}",
    "MODELS_DIR=models",
    "# Optional: uncomment and set to make colleagues enter a code once on the tester page",
    "# TESTER_CODE=choose-a-code",
]
open(".env", "w").write("\n".join(lines) + "\n")
EOF
fi

if [ -n "${CODESPACE_NAME:-}" ]; then
  BASE="https://${CODESPACE_NAME}-${PORT}.${GITHUB_CODESPACES_PORT_FORWARDING_DOMAIN:-app.github.dev}"
  # Make the port public so colleagues can open it (if this fails: Ports tab -> right-click 8000 -> Port Visibility -> Public)
  (sleep 8; gh codespace ports visibility ${PORT}:public -c "$CODESPACE_NAME" >/dev/null 2>&1 \
     && echo "== Port ${PORT} is public" \
     || echo "== Could not make port ${PORT} public automatically: Ports tab -> right-click ${PORT} -> Port Visibility -> Public") &
else
  BASE="http://localhost:${PORT}"
fi

echo
echo "======================================================================"
echo " Tester page (share this):  ${BASE}/"
echo " API docs:                  ${BASE}/docs"
echo " $(grep '^API_KEY=' .env)      (for /v1/face/verify and /v1/id/read; not needed on the tester page)"
grep -q '^TESTER_CODE=' .env && echo " Tester page access code:   $(grep '^TESTER_CODE=' .env | cut -d= -f2-)"
python - <<'EOF' || true
from app.config import Settings
s = Settings()
on = all((s.sp_tenant_id, s.sp_client_id, s.sp_client_secret, s.sp_site_id, s.sp_folder))
print(" Save photos to SharePoint:", "ON (testing)" if on else "off (setup: poc/README.md)")
EOF
echo " Stop with Ctrl+C. Start again later with:  bash start.sh"
echo " If the server crashes (for example out of memory) it restarts by itself."
echo "======================================================================"
echo

trap 'echo; echo "Stopped."; exit 0' INT TERM
while true; do
  uvicorn app.main:app --host 0.0.0.0 --port ${PORT} || true
  echo "$(date '+%H:%M:%S') server stopped; restarting in 3 s (press Ctrl+C to quit)"
  sleep 3
done
