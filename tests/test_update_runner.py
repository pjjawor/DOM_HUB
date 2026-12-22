"""Test update-runner.sh (aktualizacja z panelu) na lokalnym repo git zamiast GitHuba:
czerwone testy -> zostaje stara wersja; usluga nie wstaje -> powrot do poprzedniej; dobra wersja -> instalacja.
Wymaga roota (runner uzywa runuser) - bez roota test sie pomija. W CI: sudo -E python3 -I tests/test_update_runner.py"""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading
from pathlib import Path

if os.geteuid() != 0 or not shutil.which("git") or not shutil.which("wget"):
    print("POMINIETO: test wymaga roota, git i wget")
    sys.exit(0)

RUNNER = Path(__file__).resolve().parents[1] / "update-runner.sh"
T = Path(tempfile.mkdtemp(prefix="domhub-upd-"))
N = 0


def ok(cond, msg):
    global N
    if not cond:
        raise AssertionError(msg)
    N += 1


def sh(*args, cwd=None):
    return subprocess.run(args, cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


# --- repo z czterema wersjami ----------------------------------------------------------
work = T / "work"
work.mkdir()
sh("git", "init", "-q", "-b", "main", cwd=work)
sh("git", "config", "user.email", "t@t", cwd=work)
sh("git", "config", "user.name", "t", cwd=work)
(work / "tests").mkdir()
SHAS = {}
for name, test_ok, healthy in (("A", True, "yes"), ("B-zle-testy", False, "yes"), ("C-nie-wstaje", True, "no"), ("D", True, "yes")):
    (work / "tests" / "t.py").write_text(f"import sys, tempfile; print('test {name}', tempfile.mkdtemp()); sys.exit({0 if test_ok else 1})\n")
    (work / "install.sh").write_text(f'#!/bin/bash\necho "install {name} dla $SUDO_USER"\n'
                                     f'echo {healthy} > "$DOMHUB_OPT/healthy"\necho {name} > "$DOMHUB_OPT/installed"\n')
    sh("git", "add", "-A", cwd=work)
    sh("git", "commit", "-q", "-m", f"wersja {name}", cwd=work)
    SHAS[name[0]] = sh("git", "rev-parse", "HEAD", cwd=work)
bare = T / "repo.git"
sh("git", "clone", "-q", "--bare", str(work), str(bare))
url = "file://" + str(bare)

# --- "zainstalowana" wersja A ---------------------------------------------------------------
opt, etc, state = T / "opt", T / "etc", T / "state"
for p in (opt, etc, state):
    p.mkdir()
src = opt / "src"
sh("git", "clone", "-q", url, str(src))
sh("git", "-C", str(src), "reset", "-q", "--hard", SHAS["A"])
(opt / "healthy").write_text("yes\n")
(etc / "hub_user").write_text("root\n")


class Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        good = (opt / "healthy").read_text().strip() == "yes"
        self.send_response(200 if good else 503)
        self.end_headers()

    def log_message(self, *a):
        pass


srv = http.server.HTTPServer(("127.0.0.1", 0), Health)
threading.Thread(target=srv.serve_forever, daemon=True).start()
ENV = dict(os.environ, DOMHUB_STATE_DIR=str(state), DOMHUB_SRC=str(src), DOMHUB_OPT=str(opt), DOMHUB_ETC=str(etc),
           DOMHUB_NEW=str(T / "new"), DOMHUB_PY=sys.executable, DOMHUB_REPO=url, DOMHUB_TESTS="tests/t.py",
           DOMHUB_HEALTH_URL=f"http://127.0.0.1:{srv.server_port}/", DOMHUB_HEALTH_TRIES="2")


def run(want):
    (state / "update.request").write_text(want + "\n")
    r = subprocess.run(["bash", str(RUNNER)], env=ENV, capture_output=True, text=True, timeout=120)
    st = json.loads((state / "update.status").read_text())
    return r.returncode, st, sh("git", "-C", str(src), "rev-parse", "HEAD")


rc, st, head = run(SHAS["B"])
ok(rc == 1 and st["state"] == "error" and "nie przeszedł" in st["msg"] and head == SHAS["A"], (rc, st))
ok(not (state / "update.request").exists(), "zlecenie usuniete")
ok((opt / "installed").exists() is False, "bez instalacji przy czerwonych testach")


def leftovers():
    """(katalogi testow wypisane w logu, te z nich, ktore zostaly na dysku)"""
    used = [ln.split()[-1] for ln in (state / "update.log").read_text().splitlines() if ln.startswith("test ")]
    return used, [p for p in used if Path(p).exists() or Path(p).parent.name.startswith("domhub-testy.") and Path(p).parent.exists()]


used, left = leftovers()
ok(used and all("/domhub-testy." in p for p in used) and left == [], ("po czerwonym tescie nic nie zostaje w /tmp", used, left))

rc, st, head = run(SHAS["C"])
ok(rc == 1 and st["state"] == "error" and "przywrócono" in st["msg"] and head == SHAS["A"], (rc, st, head))
ok((opt / "installed").read_text().strip() == "A" and (opt / "REVISION").read_text().strip() == SHAS["A"],
   "po nieudanej wersji ponownie zainstalowana A")

rc, st, head = run(SHAS["D"])
ok(rc == 0 and st["state"] == "ok" and head == SHAS["D"] and st["version"] == SHAS["D"][:7], (rc, st))
ok((opt / "REVISION").read_text().strip() == SHAS["D"] and "wersja D" in (opt / "VERSION").read_text(), "REVISION i VERSION")
used, left = leftovers()
ok(len(used) >= 3 and left == [], ("po aktualizacji nic nie zostaje w /tmp", used, left))
ok("install D dla root" in (state / "update.log").read_text(), "log instalacji")

rc, st, head = run("")
ok(rc == 0 and st["state"] == "ok" and "najnowsz" in st["msg"], st)

srv.shutdown()
shutil.rmtree(T, ignore_errors=True)
print(f"TEST AKTUALIZACJI OK: {N} sprawdzen")
