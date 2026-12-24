#!/usr/bin/env bash
# DomHub - instalator dla Debiana 13 (trixie) na Chromebooku z UEFI.
# Uruchomienie:  sudo ./install.sh
# Skrypt mozna puszczac wielokrotnie - sluzy tez do aktualizacji.
set -euo pipefail

SRC="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VOSK_MODEL="vosk-model-small-pl-0.22"
VOSK_URL="https://alphacephei.com/vosk/models/${VOSK_MODEL}.zip"
PIPER_VOICE="pl_PL-gosia-medium"

c_g=$'\e[1;32m'; c_y=$'\e[1;33m'; c_r=$'\e[1;31m'; c_0=$'\e[0m'
step() { echo; echo "${c_g}==> $*${c_0}"; }
warn() { echo "${c_y}UWAGA: $*${c_0}"; WARNINGS+=("$*"); }
die()  { echo "${c_r}BLAD: $*${c_0}" >&2; exit 1; }
WARNINGS=()

[ "$(id -u)" -eq 0 ] || die "Uruchom przez sudo:  sudo ./install.sh"
HUB_USER="${SUDO_USER:-}"
{ [ -n "$HUB_USER" ] && [ "$HUB_USER" != "root" ]; } || \
  die "Zaloguj sie jako zwykly uzytkownik i uruchom:  sudo ./install.sh"
HUB_HOME="$(getent passwd "$HUB_USER" | cut -d: -f6)"
HUB_UID="$(id -u "$HUB_USER")"
[ -d "$SRC/app" ] || die "Nie widze katalogu app/ obok install.sh"

. /etc/os-release
[ "${ID:-}" = "debian" ] || warn "To nie Debian (${PRETTY_NAME:-?}). Skrypt byl pisany pod Debiana 13."
echo "System: ${PRETTY_NAME:-?}, jadro $(uname -r), uzytkownik panelu: $HUB_USER"

# --------------------------------------------------------------------------
step "1/9 Pakiety systemowe"
export DEBIAN_FRONTEND=noninteractive
apt-get update
apt-get install -y --no-install-recommends \
  xserver-xorg-core xserver-xorg-input-libinput xinit x11-xserver-utils xinput \
  libgl1-mesa-dri openbox chromium \
  pipewire pipewire-pulse pipewire-alsa wireplumber libspa-0.2-bluetooth \
  bluez alsa-utils alsa-ucm-conf dbus-user-session rtkit \
  python3 python3-venv python3-pip libportaudio2 espeak-ng \
  git curl wget unzip ca-certificates nano sqlite3 tzdata iw unattended-upgrades openssl avahi-daemon \
  fonts-inter fonts-noto-color-emoji zram-tools
for pkg in firmware-intel-sound firmware-sof-signed firmware-misc-nonfree; do
  apt-get install -y --no-install-recommends "$pkg" >/dev/null 2>&1 \
    || warn "Nie zainstalowano opcjonalnego pakietu $pkg (dzwiek moze wymagac recznej konfiguracji)"
done

# --------------------------------------------------------------------------
step "2/9 Uprawnienia uzytkownika $HUB_USER"
for grp in video audio input render bluetooth; do
  getent group "$grp" >/dev/null && usermod -aG "$grp" "$HUB_USER"
done

# --------------------------------------------------------------------------
step "3/9 Aplikacja w /opt/domhub"
install -d /opt/domhub
rm -rf /opt/domhub/app
cp -r "$SRC/app" /opt/domhub/app
install -m 644 "$SRC/requirements.txt" /opt/domhub/requirements.txt
install -m 755 "$SRC/kiosk/kiosk-start.sh" "$SRC/kiosk/kiosk-session.sh" "$SRC/kiosk/wifi-nopowersave.sh" \
  "$SRC/kiosk/battery-perms.sh" /opt/domhub/
install -m 644 "$SRC/kiosk/splash.html" /opt/domhub/kiosk-splash.html   # ekran startowy kiosku (zamiast czarnego/bialego)
# Polityka Chromium w kiosku: bez pytania o tlumaczenie strony, hasel, logowania, pobierania modeli AI w tle
install -d /etc/chromium/policies/managed
install -m 644 "$SRC/kiosk/chromium-policy.json" /etc/chromium/policies/managed/domhub.json
install -m 755 "$SRC/hubctl" /usr/local/bin/hubctl
[ -x /opt/domhub/venv/bin/python ] || python3 -m venv /opt/domhub/venv
# Wolny internet (2026-12-22: 40 KB/s): pip po przerwanym pobieraniu listy wersji mowi "from versions: none" i konczy.
pip_get() {
  local i
  for i in 1 2 3; do
    /opt/domhub/venv/bin/pip install --quiet --timeout 60 --retries 5 "$@" && return 0
    [ "$i" = 3 ] || { echo "pip: proba $i nieudana ($*), ponawiam"; sleep 5; }
  done
  return 1
}
pip_get --upgrade pip
pip_get aiohttp "tinytuya>=1.17" \
  || die "Nie udalo sie zainstalowac bibliotek Pythona (brak internetu?)"
pip_get zeroconf \
  || warn "Nie zainstalowano zeroconf - gniazdka Shelly trzeba bedzie wpisac recznie ([energy.shelly] hosts)"
pip_get "dbus-fast>=2.24" \
  || warn "Nie zainstalowano dbus-fast - bez czujnikow i glosnika Bluetooth (obecnosc telefonu dziala)"
pip_get vosk sounddevice \
  || warn "Nie zainstalowano bibliotek glosu (vosk/sounddevice) - panel zadziala bez glosu"
pip_get piper-tts \
  || warn "Nie zainstalowano Piper - mowa pojdzie przez espeak-ng"
pip_get trafilatura \
  || warn "Nie zainstalowano trafilatura - czytnik artykulow uzyje prostszego parsera"

# --------------------------------------------------------------------------
step "4/9 Modele mowy (ok. 110 MB) i katalog danych"
install -d -o "$HUB_USER" -g "$HUB_USER" /var/lib/domhub /var/lib/domhub/vosk /var/lib/domhub/piper /var/lib/domhub/mascot
if [ ! -d "/var/lib/domhub/vosk/$VOSK_MODEL" ]; then
  tmp="$(mktemp -d)"
  if curl -fL --retry 3 -o "$tmp/model.zip" "$VOSK_URL" && unzip -q "$tmp/model.zip" -d /var/lib/domhub/vosk; then
    echo "Model Vosk: OK"
  else
    warn "Nie pobrano modelu Vosk ($VOSK_URL) - glos bedzie wylaczony. Ponow: sudo ./install.sh"
  fi
  rm -rf "$tmp"
else
  echo "Model Vosk: juz jest"
fi
if [ ! -f "/var/lib/domhub/piper/$PIPER_VOICE.onnx" ]; then
  /opt/domhub/venv/bin/python -m piper.download_voices "$PIPER_VOICE" --data-dir /var/lib/domhub/piper \
    && echo "Glos Piper: OK" \
    || warn "Nie pobrano glosu Piper ($PIPER_VOICE) - mowa pojdzie przez espeak-ng"
else
  echo "Glos Piper: juz jest"
fi
chown -R "$HUB_USER:$HUB_USER" /var/lib/domhub
echo "Baza zuzycia pradu: /var/lib/domhub/energy.db (tworzy ja usluga)"

# --------------------------------------------------------------------------
step "5/9 Konfiguracja w /etc/domhub"
install -d -o "$HUB_USER" -g "$HUB_USER" -m 750 /etc/domhub
[ -f /etc/domhub/config.toml ] || install -o "$HUB_USER" -g "$HUB_USER" -m 640 "$SRC/config.example.toml" /etc/domhub/config.toml
install -o "$HUB_USER" -g "$HUB_USER" -m 644 "$SRC/config.example.toml" /etc/domhub/config.example.toml
grep -q '^\[energy\]' /etc/domhub/config.toml \
  || warn "W /etc/domhub/config.toml brak sekcji [energy] - dziala z domyslnymi; wzor: /etc/domhub/config.example.toml"
[ -f /etc/domhub/kiosk.env ]   || install -o "$HUB_USER" -g "$HUB_USER" -m 644 "$SRC/kiosk/kiosk.env" /etc/domhub/kiosk.env
timedatectl set-timezone Europe/Warsaw 2>/dev/null || true

# --------------------------------------------------------------------------
step "6/9 System: podswietlenie, klapa, usypianie, zram, Bluetooth"
cat > /etc/udev/rules.d/90-domhub-backlight.rules <<'EOF'
ACTION=="add", SUBSYSTEM=="backlight", RUN+="/bin/chgrp video /sys/class/backlight/%k/brightness", RUN+="/bin/chmod g+w /sys/class/backlight/%k/brightness"
EOF
udevadm control --reload-rules && udevadm trigger --subsystem-match=backlight --action=add || true
install -d /etc/systemd/logind.conf.d
cat > /etc/systemd/logind.conf.d/domhub.conf <<'EOF'
[Login]
HandleLidSwitch=ignore
HandleLidSwitchExternalPower=ignore
HandleLidSwitchDocked=ignore
HandlePowerKey=poweroff
IdleAction=ignore
EOF
systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target >/dev/null 2>&1 || true
if [ -f /etc/default/zramswap ]; then
  sed -i -e 's/^#\?ALGO=.*/ALGO=zstd/' -e 's/^#\?PERCENT=.*/PERCENT=50/' /etc/default/zramswap
  systemctl restart zramswap >/dev/null 2>&1 || true
fi
systemctl enable --now bluetooth >/dev/null 2>&1 || warn "Usluga bluetooth nie wystartowala"
# Wi-Fi bez oszczedzania energii: karta nie "zasypia", odczyty gniazdek co 20 s sa stabilniejsze
cat > /etc/systemd/system/domhub-wifi-nopowersave.service <<'UNIT'
[Unit]
Description=DomHub: wylacz oszczedzanie energii karty Wi-Fi
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/domhub/wifi-nopowersave.sh

[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable --now domhub-wifi-nopowersave.service >/dev/null 2>&1 || warn "Nie wylaczono oszczedzania energii Wi-Fi"
# Ochrona baterii: DomHub sam wstrzymuje ladowanie przy 80% (app/domhub/care/battery.py) - potrzebuje prawa zapisu do jednego pliku w /sys
cat > /etc/systemd/system/domhub-battery.service <<'UNIT'
[Unit]
Description=DomHub: prawo do wstrzymywania ladowania baterii
[Service]
Type=oneshot
ExecStart=/opt/domhub/battery-perms.sh
[Install]
WantedBy=multi-user.target
UNIT
systemctl daemon-reload
systemctl enable domhub-battery.service >/dev/null 2>&1 || true
systemctl restart --no-block domhub-battery.service >/dev/null 2>&1 || warn "Nie ustawiono praw do sterowania ladowaniem baterii"
# automatyczne poprawki bezpieczenstwa Debiana (domyslna konfiguracja: tylko security)
printf 'APT::Periodic::Update-Package-Lists "1";\nAPT::Periodic::Unattended-Upgrade "1";\n' > /etc/apt/apt.conf.d/20auto-upgrades

# --------------------------------------------------------------------------
step "7/9 Kiosk: autologowanie na tty1 i start panelu"
install -d /etc/systemd/system/getty@tty1.service.d
cat > /etc/systemd/system/getty@tty1.service.d/domhub-autologin.conf <<EOF
[Service]
ExecStart=
ExecStart=-/sbin/agetty --autologin $HUB_USER --noclear %I \$TERM
EOF
profile="$HUB_HOME/.profile"
[ -f "$HUB_HOME/.bash_profile" ] && profile="$HUB_HOME/.bash_profile"
if ! grep -q "domhub-kiosk" "$profile" 2>/dev/null; then
  cat >> "$profile" <<'EOF'

# >>> domhub-kiosk >>> (dodane przez install.sh; usun ten blok, zeby wylaczyc autostart panelu)
if [ -z "${DISPLAY:-}" ] && [ "$(tty)" = "/dev/tty1" ]; then
  /opt/domhub/kiosk-start.sh
  exit
fi
# <<< domhub-kiosk <<<
EOF
  chown "$HUB_USER:$HUB_USER" "$profile"
fi

# --------------------------------------------------------------------------
step "8/9 Usluga DomHub (systemd --user)"
unit_dir="$HUB_HOME/.config/systemd/user"
install -d -o "$HUB_USER" -g "$HUB_USER" "$HUB_HOME/.config" "$HUB_HOME/.config/systemd" \
  "$unit_dir" "$unit_dir/default.target.wants" "$HUB_HOME/.local" "$HUB_HOME/.local/share"
cat > "$unit_dir/domhub.service" <<'EOF'
[Unit]
Description=DomHub - domowe centrum dowodzenia
After=pipewire.service wireplumber.service

[Service]
ExecStart=/opt/domhub/venv/bin/python /opt/domhub/app/hub.py
# gdyby usluga padla w trakcie schodzenia baterii do 80%: ladowanie wraca do zwyklego (nigdy nie rozladuje sie do zera)
ExecStopPost=-/bin/sh -c 'for f in /sys/class/power_supply/BAT*/charge_behaviour; do [ -w "$$f" ] && echo auto > "$$f"; done; true'
Environment=PYTHONUNBUFFERED=1
Restart=always
RestartSec=5
TimeoutStopSec=20

[Install]
WantedBy=default.target
EOF
ln -sf "$unit_dir/domhub.service" "$unit_dir/default.target.wants/domhub.service"

# Aktualizacje z panelu: usluga (uzytkownik) zapisuje /var/lib/domhub/update.request,
# systemowa jednostka (root) widzi plik i uruchamia update-runner.sh (testy -> instalacja -> kontrola).
echo "$HUB_USER" > /etc/domhub/hub_user
install -m 755 "$SRC/update-runner.sh" /opt/domhub/update-runner.sh
cat > /etc/systemd/system/domhub-update.path <<'EOF'
[Unit]
Description=DomHub - aktualizacja zlecona z panelu

[Path]
PathExists=/var/lib/domhub/update.request

[Install]
WantedBy=multi-user.target
EOF
cat > /etc/systemd/system/domhub-update.service <<'EOF'
[Unit]
Description=DomHub - aktualizacja z GitHuba (testy, instalacja, kontrola)
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
ExecStart=/opt/domhub/update-runner.sh
Nice=10
TimeoutStartSec=45min
EOF
chown -R "$HUB_USER:$HUB_USER" "$HUB_HOME/.config/systemd"
loginctl enable-linger "$HUB_USER"
systemctl daemon-reload
systemctl enable --now domhub-update.path >/dev/null 2>&1 || warn "Nie wlaczono aktualizacji z panelu (domhub-update.path)"
if [ -S "/run/user/$HUB_UID/bus" ]; then
  as_user() { sudo -u "$HUB_USER" XDG_RUNTIME_DIR="/run/user/$HUB_UID" \
              DBUS_SESSION_BUS_ADDRESS="unix:path=/run/user/$HUB_UID/bus" "$@"; }
  as_user systemctl --user daemon-reload || true
  as_user systemctl --user restart domhub.service || warn "Usluga wystartuje po restarcie"
fi

# --------------------------------------------------------------------------
step "9/9 Gotowe"
if [ ${#WARNINGS[@]} -gt 0 ]; then
  echo "${c_y}Ostrzezenia z instalacji:${c_0}"
  printf '  - %s\n' "${WARNINGS[@]}"
fi
cat <<EOF

Co dalej:
  1. Uruchom ponownie:            sudo reboot
     Po restarcie Chromebook sam pokaze panel (na razie w trybie demo).
  2. Dzwiek (jednorazowo):        hubctl audio-setup      (wybierz: sst)
  3. Swiatla i gniazdka Tuya:     hubctl import-devices PLIK  albo  hubctl tuya-wizard
  4. Pomiar pradu:                hubctl energy           (urzadzenia z pomiarem dochodza same)
  5. Klucz Gemini, arkusz:        hubctl edit
  6. Gdy cos nie dziala:          hubctl diag              (wynik wklej do rozmowy)
EOF
