#!/bin/sh
# Jarvis gozetmeni. tmux penceresinde calisir (launchd -> tmux -> bu betik).
# Bu dosya ic diskte durur (~/.jarvis/bin). Harici disk yoksa ya da izin yoksa cokmeden bekler, tekrar dener.
ROLE="${1:-dispatcher}"
REPO="__REPO__"
JHOME="$HOME/.jarvis"
export PATH="/opt/homebrew/bin:$HOME/.local/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin"
export LANG="en_US.UTF-8"
mkdir -p "$JHOME/logs" "$JHOME/state"
LOG="$JHOME/logs/supervisor.log"
log() { echo "$(date '+%Y-%m-%dT%H:%M:%S') [$ROLE] $*" >> "$LOG"; }
if [ -f "$JHOME/env" ]; then set -a; . "$JHOME/env"; set +a; fi

while :; do
  if [ ! -d "$REPO" ]; then
    log "bekliyor: $REPO yok (harici diskteyse disk takili degil)"
    echo '{"repo": false, "why": "disk takili degil"}' > "$JHOME/state/access-$ROLE.json"
    sleep 60; continue
  fi
  if [ ! -r "$REPO/bin/jarvis" ] || ! ls "$REPO" >/dev/null 2>&1; then
    log "bekliyor: $REPO okunamiyor (Tam Disk Erisimi yok: KURULUM #1)"
    echo '{"repo": false, "why": "izin yok"}' > "$JHOME/state/access-$ROLE.json"
    sleep 60; continue
  fi
  echo '{"repo": true}' > "$JHOME/state/access-$ROLE.json"
  log "basliyor"
  /usr/bin/python3 "$REPO/bin/jarvis" "_$ROLE"
  log "kapandi (cikis $?), 15 sn sonra yeniden"
  sleep 15
done
