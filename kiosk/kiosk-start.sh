#!/usr/bin/env bash
# Uruchamiane z ~/.profile na tty1: startuje X z panelem.
ROTATE=normal; HIDE_CURSOR=1
[ -f /etc/domhub/kiosk.env ] && . /etc/domhub/kiosk.env
LOG="$HOME/.local/share/domhub-x.log"
mkdir -p "$(dirname "$LOG")"
xargs=()
[ "${HIDE_CURSOR:-1}" = "1" ] && xargs+=(-nocursor)
start=$(date +%s)
startx /opt/domhub/kiosk-session.sh -- "${xargs[@]}" vt1 >"$LOG" 2>&1
if [ $(( $(date +%s) - start )) -lt 15 ]; then
  echo
  echo "Panel (X) zakonczyl sie od razu. Log: $LOG"
  echo "Polacz sie przez SSH i uruchom: hubctl diag"
  echo "Kolejna proba za 30 s..."
  sleep 30
fi
