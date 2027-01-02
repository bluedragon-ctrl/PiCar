#!/usr/bin/env bash
# Run on the Raspberry Pi, as your normal user. Gets the newest code from GitHub
# and (re)starts the service. Safe to run again: this is also the update command.
#   deploy/install.sh [branch]     default: the branch that is checked out
set -euo pipefail

# In a function, so that bash has read it all before git replaces this file.
main() {
  local port=${PICAR_PORT:-8000} dir branch commit python
  if [ "$(id -u)" = 0 ]; then
    echo "Run this as your normal user, not with sudo." >&2
    exit 1
  fi
  cd "$(dirname "${BASH_SOURCE[0]}")/.."
  dir=$PWD
  python=$(command -v python3)
  "$python" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || {
    echo "Python 3.9 or newer is needed." >&2
    exit 1
  }

  branch=${1:-$(git symbolic-ref --short HEAD)}
  git fetch origin "+refs/heads/$branch:refs/remotes/origin/$branch"
  git checkout "$branch"
  git merge --ff-only "origin/$branch"
  commit=$(git rev-parse --short HEAD)

  sudo tee /etc/systemd/system/picar.service >/dev/null <<UNIT
[Unit]
Description=PiCar control application
After=network.target

[Service]
User=$(id -un)
WorkingDirectory=$dir
Environment=PYTHONUNBUFFERED=1 PICAR_COMMIT=$commit
ExecStart=$python -m picar --car real --host 0.0.0.0 --port $port
Restart=on-failure
RestartSec=2

[Install]
WantedBy=multi-user.target
UNIT
  sudo systemctl daemon-reload
  sudo systemctl enable picar
  sudo systemctl restart picar

  # The commit in the answer proves that the new version is the one running.
  for _ in $(seq 20); do
    if "$python" - "$port" "$commit" 2>/dev/null <<'CHECK'
import json, sys, urllib.request
url = f"http://127.0.0.1:{sys.argv[1]}/api/status"
status = json.load(urllib.request.urlopen(url, timeout=2))
sys.exit(status["commit"] != sys.argv[2])
CHECK
    then
      echo "PiCar $commit is running: http://$(hostname -I | cut -d' ' -f1):$port"
      exit 0
    fi
    sleep 0.5
  done
  echo "PiCar $commit did not start:" >&2
  sudo journalctl -u picar -n 30 --no-pager >&2
  exit 1
}

main "$@"
