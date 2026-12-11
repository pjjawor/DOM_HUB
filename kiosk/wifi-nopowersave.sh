#!/bin/sh
# Wylacza oszczedzanie energii na wszystkich kartach Wi-Fi (uruchamiane przez systemd przy starcie).
for d in $(iw dev 2>/dev/null | awk '/Interface/{print $2}'); do
  iw dev "$d" set power_save off && echo "$d: power_save off"
done
exit 0
