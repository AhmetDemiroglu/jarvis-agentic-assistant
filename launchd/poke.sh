#!/bin/sh
# Zamanlanmis isler tmux sunucusu uzerinden calisir: boylece tmux'a verilen disk izni onlara da gecer.
#   poke.sh nightly | brief | voice
export PATH="/opt/homebrew/bin:$HOME/.local/bin:/usr/bin:/bin"
REPO="__REPO__"
JHOME="$HOME/.jarvis"
T="tmux -L jarvis"
case "$1" in
  nightly)
    # Temiz oturum: dispatcher surecini kapat, gozetmen yenisini acar.
    [ -f "$JHOME/state/dispatcher.pid" ] && kill -TERM "$(cat "$JHOME/state/dispatcher.pid")" 2>/dev/null
    echo "$(date '+%Y-%m-%dT%H:%M:%S') [nightly] dispatcher yeniden baslatildi" >> "$JHOME/logs/supervisor.log"
    ;;
  brief)
    $T run-shell -b "/usr/bin/python3 $REPO/bin/jarvis brief >> $JHOME/logs/brief.log 2>&1"
    ;;
  voice)
    i=0
    while ! $T has-session -t jarvis 2>/dev/null; do i=$((i+1)); [ $i -gt 30 ] && exit 0; sleep 10; done
    $T list-windows -t jarvis -F '#W' | grep -qx voice || $T new-window -d -t jarvis -n voice "$JHOME/bin/supervise.sh voice"
    ;;
esac
