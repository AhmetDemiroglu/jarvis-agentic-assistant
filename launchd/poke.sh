#!/bin/sh
# Zamanlanmis isler tmux sunucusu uzerinden calisir: boylece tmux'a verilen disk izni onlara da gecer.
#   poke.sh nightly | brief | voice | voice-boot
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
  voice|voice-boot)
    # voice: oturum acilisinda launchd calistirir. voice-boot: tmux sunucusu her basladiginda tmux.conf calistirir,
    # boylece sunucu yeniden baslayinca ses penceresi de geri gelir. Ikisi ayni anda calisabilir: kilit tek pencere acar.
    if [ "$1" = voice-boot ]; then
      /usr/bin/python3 -c 'import json,os,sys; sys.exit(0 if (json.load(open(os.path.expanduser("~/.jarvis/config.json"))).get("voice") or {}).get("enabled") else 1)' 2>/dev/null || exit 0
    fi
    i=0
    while ! $T has-session -t jarvis 2>/dev/null; do i=$((i+1)); [ $i -gt 30 ] && exit 0; sleep 10; done
    L="$JHOME/state/voice-open.lock"
    mkdir -p "$JHOME/state"
    find "$L" -maxdepth 0 -mmin +2 -exec rmdir {} \; 2>/dev/null
    # Kilit alinamazsa 5 sn beklenir, sonra yine denenir: yarida kalmis bir kilit pencereyi engellemez.
    n=0
    until mkdir "$L" 2>/dev/null; do n=$((n+1)); [ $n -gt 5 ] && break; sleep 1; done
    $T list-windows -t jarvis -F '#W' | grep -qx voice || $T new-window -d -t jarvis -n voice "$JHOME/bin/supervise.sh voice"
    rmdir "$L" 2>/dev/null
    ;;
esac
