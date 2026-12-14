"""Straznik bialego ekranu w kiosk/kiosk-session.sh: atrapy chromium/curl/xinput, prawdziwy skrypt bash.
Sprawdza: restart Chromium, gdy panel nie polaczy sie z usluga; brak restartu, gdy usluga sama sie restartuje;
restart, gdy panel zniknie pozniej; czyszczenie pamieci podrecznej i restart X po serii porazek;
jedno --disable-features z dolaczonymi flagami uzytkownika (Chromium bierze tylko ostatnie)."""
import os, signal, stat, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
n_ok = 0


def ok(cond, msg):
    global n_ok
    if not cond:
        raise SystemExit(f"BLAD: {msg}")
    n_ok += 1


def stub(path: Path, body: str):
    path.write_text("#!/bin/bash\n" + body)
    path.chmod(path.stat().st_mode | stat.S_IEXEC)


def setup(plan: list[str], flags: str = ""):
    t = Path(tempfile.mkdtemp())
    b = t / "bin"; b.mkdir()
    for name in ("xset", "xrandr", "xinput", "openbox", "pkill"):
        stub(b / name, "exit 0\n")
    stub(b / "chromium", f'''T="{t}"
n=$(( $(cat "$T/count" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$T/count"
printf '%s\\n' "$@" > "$T/args.$n"
plan="$(sed -n "${{n}}p" "$T/plan")"; plan="${{plan:-ok}}"
trap 'echo 0 > "$T/clients"; exit 0' TERM
if [ "$plan" = ok ]; then echo 1 > "$T/clients"; elif [ "$plan" = crash ]; then exit 1; else echo 0 > "$T/clients"; fi
while true; do sleep 0.1; done
''')
    stub(b / "curl", f'''T="{t}"
for a; do url="$a"; done
case "$url" in
  *api/kiosk) [ -f "$T/down" ] && exit 7; echo "{{\\"clients\\": $(cat "$T/clients" 2>/dev/null || echo 0), \\"idle\\": 0}}" ;;
  *) [ -f "$T/down" ] && exit 7; exit 0 ;;
esac
''')
    (t / "plan").write_text("\n".join(plan) + "\n")
    (t / "kiosk.env").write_text(f'CHROMIUM_FLAGS="{flags}"\n')
    prof = t / "home/.config/domhub-chromium/Default"; prof.mkdir(parents=True)
    (prof / "Cache").mkdir()
    env = dict(os.environ, PATH=f"{b}:{os.environ['PATH']}", HOME=str(t / "home"), KIOSK_ENV=str(t / "kiosk.env"),
               KIOSK_LOAD_SECONDS="2", KIOSK_CHECK_SECONDS="1",
               KIOSK_SPLASH=str(t / "brak-ekranu-startowego.html"))  # nie prawdziwy plik z /opt/domhub
    return t, env


def launches(t: Path) -> int:
    try:
        return int((t / "count").read_text())
    except (OSError, ValueError):
        return 0


def start(env):
    return subprocess.Popen(["bash", str(ROOT / "kiosk/kiosk-session.sh")], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True, start_new_session=True)


def stop(p):
    try:
        os.killpg(p.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    return p.communicate(timeout=10)[0]


def wait_for(cond, timeout):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.2)
    return False


# --- 1. bialy ekran przy starcie -> sam restart Chromium -> panel; potem panel znika -> restart --------------
t, env = setup(["white", "ok"], flags="--disable-gpu --disable-features=Foo")
p = start(env)
ok(wait_for(lambda: launches(t) == 2, 15), ("restart po bialym ekranie", launches(t)))
time.sleep(4)
ok(launches(t) == 2, "dzialajacy panel: bez restartow")
(t / "down").write_text("1")          # usluga w restarcie (np. po aktualizacji) - to nie wina Chromium
time.sleep(5)
ok(launches(t) == 2, "usluga niedostepna: Chromium zostaje")
(t / "down").unlink()
(t / "clients").write_text("0")       # panel zniknal (np. zawieszona karta)
ok(wait_for(lambda: launches(t) == 3, 12), ("restart, gdy panel zniknie", launches(t)))
out = stop(p)
ok("bialy ekran" in out and "panel dziala (po 1 nieudanych probach)" in out and "panel zniknal" in out, out)
args = (t / "args.1").read_text().splitlines()
feats = [a for a in args if a.startswith("--disable-features=")]
ok(len(feats) == 1 and feats[0].endswith(",Foo") and "Translate" in feats[0] and "TranslateUI" in feats[0], feats)
ok("--disable-gpu" in args and "--disable-features=Foo" not in args and "--disable-translate" in args, args)
ok(any(a.startswith("--app=http://127.0.0.1:8080/") for a in args), "adres panelu")

# --- 2. biale ekrany raz za razem: czyszczenie pamieci podrecznej, po 4 probach restart X (wyjscie z sesji) ----
t, env = setup(["white", "white", "crash", "white", "white"])
p = start(env)
try:
    rc = p.wait(timeout=40)
except subprocess.TimeoutExpired:
    rc = None
out = stop(p)
ok(rc == 1 and launches(t) == 4, ("4 porazki -> wyjscie z sesji X", rc, launches(t), out))
ok("czyszcze pamiec podreczna" in out and not (t / "home/.config/domhub-chromium/Default/Cache").exists(), out)
ok("Chromium zakonczyl sie" in out and "uruchamiam caly ekran (X) od nowa" in out, out)

# --- 3. usluga wstaje dopiero po chwili: czekanie nie liczy sie jako porazka --------------------------------
t, env = setup(["ok"])
(t / "down").write_text("1")
p = start(env)
time.sleep(4)
(t / "down").unlink()
time.sleep(3)
out = stop(p)
ok(launches(t) == 1 and "bialy ekran" not in out, ("bez falszywego alarmu", launches(t), out))

# --- 3b. ekran startowy: Chromium od razu z ciemnym ekranem startowym (adres panelu we fragmencie) --------------
t, env = setup(["ok"])
(t / "splash.html").write_text("<html></html>")
env["KIOSK_SPLASH"] = str(t / "splash.html")
(t / "down").write_text("1")                    # usluga jeszcze nie wstala - Chromium i tak startuje od razu
p = start(env)
ok(wait_for(lambda: launches(t) == 1, 5), ("Chromium bez czekania na usluge", launches(t)))
args = (t / "args.1").read_text().splitlines()
ok(f"--app=file://{t / 'splash.html'}#http://127.0.0.1:8080/" in args, args)
(t / "down").unlink()
time.sleep(3)
out = stop(p)
ok(launches(t) == 1 and "bialy ekran" not in out, ("ekran startowy bez falszywego alarmu", launches(t), out))
ok('kiosk/splash.html" /opt/domhub/kiosk-splash.html' in (ROOT / "install.sh").read_text(), "instalator kopiuje ekran startowy")
spl = (ROOT / "kiosk/splash.html").read_text()
ok("location.replace(url)" in spl and "#0b0e13" in spl and "hubctl diag" in spl, "ekran startowy: ciemny, przejscie do panelu")

# --- 4. polityka Chromium: bez pytania o tlumaczenie strony; instalator ja kopiuje -------------------------
import json  # noqa: E402
pol = json.loads((ROOT / "kiosk/chromium-policy.json").read_text())
ok(pol["TranslateEnabled"] is False and pol["PasswordManagerEnabled"] is False, pol)
ins = (ROOT / "install.sh").read_text()
ok("kiosk/chromium-policy.json\" /etc/chromium/policies/managed/domhub.json" in ins and "avahi-daemon" in ins, "install.sh")

print(f"TEST KIOSKU OK: {n_ok} sprawdzen")
sys.exit(0)
