#!/usr/bin/env bash
# Sesja X: obrot ekranu, dotyk, Chromium na pelnym ekranie.
ROTATE=normal; DISABLE_KEYBOARD=0; URL="http://127.0.0.1:8080/"; CHROMIUM_FLAGS=""
[ -f /etc/domhub/kiosk.env ] && . /etc/domhub/kiosk.env

xset s off; xset s noblank; xset -dpms     # wygaszaniem steruje panel (podswietlenie)

OUT="$(xrandr | awk '/ connected/{print $1; exit}')"
if [ -n "$OUT" ]; then
  xrandr --output "$OUT" --rotate "${ROTATE:-normal}"
  xinput list --name-only | grep -i -E 'touch|elan|atmel|goodix|raydium' | grep -v -i -E 'pad|keyboard' |
  while read -r name; do
    for id in $(xinput list --id-only "pointer:$name" 2>/dev/null); do
      xinput map-to-output "$id" "$OUT" 2>/dev/null
    done
  done
fi

if [ "${DISABLE_KEYBOARD:-0}" = "1" ]; then
  xinput list --name-only | grep -i -E 'AT Translated|cros.ec.*keyb|chromeos.*keyb' |
  while read -r name; do xinput disable "keyboard:$name" 2>/dev/null; done
fi

openbox &

# poczekaj na usluge (maks. 60 s)
for _ in $(seq 60); do
  curl -fs -o /dev/null "${URL}api/state" && break
  sleep 1
done

PROFILE="$HOME/.config/domhub-chromium"
while true; do
  # po twardym wylaczeniu Chromium pokazuje dymek "przywroc strony" - kasujemy flage
  sed -i 's/"exited_cleanly":false/"exited_cleanly":true/; s/"exit_type":"Crashed"/"exit_type":"Normal"/' \
    "$PROFILE/Default/Preferences" 2>/dev/null
  chromium --kiosk --app="$URL" --user-data-dir="$PROFILE" \
    --no-first-run --noerrdialogs --disable-infobars --disable-session-crashed-bubble \
    --disable-translate --disable-features=Translate,TranslateUI \
    --overscroll-history-navigation=0 --disable-pinch --touch-events=enabled \
    --autoplay-policy=no-user-gesture-required --password-store=basic \
    --check-for-update-interval=31536000 --force-device-scale-factor=1 --lang=pl \
    --disable-features=Vulkan ${CHROMIUM_FLAGS}
  sleep 2
done
