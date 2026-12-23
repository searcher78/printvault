"""Der Eingang: neue Dateien annehmen und Archive entpacken.

Geschrieben wird ausschließlich in EINGANG_DIR. Ein Archiv wird erst gelöscht, wenn
7-Zip ohne Fehler und Warnung fertig ist und Anzahl und Größe der Dateien stimmen.
"""
import logging
import os
import re
import secrets
import shutil
import subprocess
import threading
import time

from teile import CAD, IMAGE, MESH, SLICER, STRUKTUR, SUP, UNSUP, ext

log = logging.getLogger("printvault")
UNFERTIG = re.compile(r"\.(?:part|crdownload|download|tmp|partial|opdownload)$", re.I)
MUELL = re.compile(r"^(?:__MACOSX|\.DS_Store|\._.*|Thumbs\.db|desktop\.ini)$", re.I)
NICHTSSAGEND = re.compile(r"^(?:files?|archive?|archiv|downloads?|dateien|models?|zip|new folder|neuer ordner|[\d\W_]+|[0-9a-f-]{16,})$", re.I)
ERLAUBT = MESH | set(SLICER) | CAD | IMAGE | {"zip", "rar", "7z", "pdf", "txt", "gcode", "md", "mtl"}
BAND = re.compile(r"^(?P<s>.+?)(?:\.part(?P<a>\d+)\.rar|\.(?:7z|zip|rar)\.(?P<b>\d{3})|\.(?P<c>[rz]\d\d))$", re.I)
TIEFE, RESERVE = 9, 5_000_000_000


class Fehler(Exception):
    pass


def sauber(name, laenge=150):
    """Ein Name, der auf jeder Freigabe funktioniert und nirgendwohin zeigt."""
    n = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]+', " ", name).strip(" .")
    n = re.sub(r"\s+", " ", n)
    s, p, e = n.rpartition(".")
    if not p or len(e) > 8:
        s, p, e = n, "", ""
    while len((s + p + e).encode()) > laenge:
        s = s[:-1]
    return (s.strip() + p + e) or "Ohne Namen"


def annehmbar(name):
    return ext(name) in ERLAUBT or bool(BAND.match(name))


def frei(pfad):
    """Hängt (2), (3) … an, bis der Name noch nicht vergeben ist."""
    if not os.path.lexists(pfad):
        return pfad
    s, e = os.path.splitext(pfad) if not os.path.isdir(pfad) else (pfad, "")
    n = 2
    while os.path.lexists(f"{s} ({n}){e}"):
        n += 1
    return f"{s} ({n}){e}"


def archive(namen):
    """Archive in einem Ordner: [(erster Band, alle Bände, Name ohne Endung)]"""
    baende, out = {}, []
    for n in namen:
        m = BAND.match(n)
        if m:
            baende.setdefault((m["s"].lower(), "rz" if m["c"] else "nr"), []).append((int(m["a"] or m["b"] or m["c"][1:]), n, m["s"]))
    for n in namen:
        if BAND.match(n) or ext(n) not in ("zip", "rar", "7z"):
            continue
        s = n.rsplit(".", 1)[0]
        out.append((n, [n] + [x[1] for x in sorted(baende.pop((s.lower(), "rz"), []))], s))
    for (_, art), L in baende.items():
        L.sort()
        s = re.sub(r"\.(?:7z|zip|rar)$", "", L[0][2], flags=re.I)
        if art == "nr" and L[0][0] == 1:
            out.append((L[0][1], [x[1] for x in L], s))
        else:
            out.append((None, [x[1] for x in L], s))  # der erste Band fehlt
    return out


def _7z(*arg, zeit=7200):
    try:
        return subprocess.run(["7z", *arg], capture_output=True, text=True, errors="replace", timeout=zeit, stdin=subprocess.DEVNULL,
                              preexec_fn=lambda: os.nice(10), env={**os.environ, "LC_ALL": "C.UTF-8"})
    except subprocess.TimeoutExpired:
        raise Fehler("Das Entpacken hat zu lange gedauert")
    except FileNotFoundError:
        raise Fehler("7-Zip fehlt")


def _grund(r):
    t = (r.stdout + r.stderr).lower()
    if "enter password" in t or "wrong password" in t:
        return "Das Archiv ist mit einem Passwort geschützt"
    if "no space" in t or "not enough space" in t:
        return "Der Speicherplatz reicht nicht"
    if "missing volume" in t or "unexpected end" in t or "unavailable" in t:
        return "Das Archiv ist unvollständig, es fehlt ein Teil oder der Download wurde abgebrochen"
    return "Das Archiv ist beschädigt oder unvollständig"


def inhalt(p):
    """(Anzahl Dateien, Summe der Größen) laut Inhaltsverzeichnis des Archivs."""
    r = _7z("l", "-slt", "-ba", "--", p, zeit=600)
    if r.returncode:
        raise Fehler(_grund(r))
    n = summe = 0
    for block in re.split(r"\n\s*\n", r.stdout):
        d = dict(z.split(" = ", 1) for z in block.splitlines() if " = " in z)
        if not d.get("Path") or d.get("Folder") == "+" or d.get("Attributes", "").startswith("D") or d.get("Symbolic Link"):
            continue
        if d.get("Encrypted") == "+":
            raise Fehler("Das Archiv ist mit einem Passwort geschützt")
        n += 1
        summe += int(d.get("Size") or 0)
    if not n:
        raise Fehler("Das Archiv ist leer oder beschädigt")
    return n, summe


def _freigeben(p):
    """Rechte wie bei Unraid üblich, damit die Dateien auch über die Freigabe änderbar sind."""
    for d, _, fs in os.walk(p):
        for x, r in [(d, 0o777)] + [(os.path.join(d, f), 0o666) for f in fs]:
            try:
                os.chmod(x, r)
                os.chown(x, 99, 100)
            except OSError:
                pass


def entpacken(ordner, erster, alle, name):
    """Entpackt ein Archiv neben sich selbst und gibt den neuen Ordner zurück."""
    if not erster:
        raise Fehler("Der erste Teil des Archivs fehlt")
    p = os.path.join(ordner, erster)
    n, summe = inhalt(p)
    if shutil.disk_usage(ordner).free < summe + RESERVE:
        raise Fehler("Der Speicherplatz reicht nicht")
    tmp = os.path.join(ordner, ".entpackt-" + secrets.token_hex(4))
    os.mkdir(tmp)
    try:
        r = _7z("x", "-y", "-o" + tmp, "--", p)
        if r.returncode:
            raise Fehler(_grund(r))
        z = g = 0
        for d, ds, fs in os.walk(tmp):
            for x in ds + fs:
                q = os.path.join(d, x)
                if os.path.islink(q):
                    os.unlink(q)
                elif x in fs:
                    z, g = z + 1, g + os.path.getsize(q)
        if (z, g) != (n, summe):
            raise Fehler("Nach dem Entpacken fehlen Dateien")
        for d, ds, fs in os.walk(tmp, topdown=False):
            for x in ds + fs:
                try:
                    x.encode()
                except UnicodeEncodeError:  # Name in alter Kodierung
                    os.rename(os.path.join(d, x), frei(os.path.join(d, os.fsencode(x).decode("cp437"))))
        for d, ds, fs in os.walk(tmp, topdown=False):
            for x in fs:
                if MUELL.match(x):
                    os.unlink(os.path.join(d, x))
            for x in ds:
                if x == "__MACOSX":
                    shutil.rmtree(os.path.join(d, x))
        innen, ziel = tmp, sauber(re.sub(r"\s*\(\d\)$", "", name))
        for _ in range(3):  # ein einzelner Ordner im Archiv ist nur Verpackung
            k = os.listdir(innen)
            if len(k) != 1 or not os.path.isdir(os.path.join(innen, k[0])) or STRUKTUR.match(k[0]) or SUP.search(k[0]) or UNSUP.search(k[0]):
                break
            innen = os.path.join(innen, k[0])
            if NICHTSSAGEND.match(ziel):
                ziel = sauber(k[0])
        ziel = frei(os.path.join(ordner, ziel))
        _freigeben(innen)
        os.rename(innen, ziel)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    for x in alle:
        os.unlink(os.path.join(ordner, x))
    return ziel


class Eingang:
    def __init__(self, pfad, fertig, ruhe=20):
        self.pfad, self.fertig, self.ruhe = pfad, fertig, ruhe
        self.an = bool(pfad) and os.path.isdir(pfad) and os.access(pfad, os.W_OK)
        self.laeuft, self.fehler, self.ende = "", {}, False
        self.los = threading.Event()
        self.offen = 0  # laufende Uploads
        if not self.an:
            return
        try:
            os.chmod(pfad, 0o777)
            os.chown(pfad, 99, 100)
        except OSError:
            pass
        for d, ds, fs in os.walk(pfad):  # Reste eines Neustarts, nur eigene Zwischendateien
            for x in [x for x in ds if re.fullmatch(r"\.entpackt-[0-9a-f]{8}", x)]:
                shutil.rmtree(os.path.join(d, x), ignore_errors=True)
                ds.remove(x)
            for x in fs:
                if re.fullmatch(r"\.hochladen-[0-9a-f]{8}", x):
                    os.unlink(os.path.join(d, x))
        self._beobachten()
        threading.Thread(target=self._schleife, daemon=True).start()
        self.los.set()

    def _beobachten(self):
        try:
            from watchdog.events import FileSystemEventHandler
            from watchdog.observers import Observer
        except ImportError:
            return
        los, wurzel = self.los, self.pfad

        class Melder(FileSystemEventHandler):
            def on_any_event(self, e):
                rel = os.path.relpath(os.fsdecode(e.src_path), wurzel)
                if e.event_type in ("created", "modified", "moved", "deleted", "closed") and not any(t.startswith(".") and t != "." for t in rel.split("/")):
                    los.set()
        try:
            self.waechter = Observer()
            self.waechter.schedule(Melder(), wurzel, recursive=True)
            self.waechter.daemon = True
            self.waechter.start()
        except OSError as e:
            log.warning("Der Eingang wird nicht laufend beobachtet: %s", e)

    def bild(self):
        out = {}
        for d, ds, fs in os.walk(self.pfad):
            ds[:] = [x for x in ds if not x.startswith(".") and not (d == self.pfad and x == "_Duplikate")]
            for f in fs:
                if not f.startswith("."):
                    try:
                        s = os.stat(os.path.join(d, f), follow_symlinks=False)
                    except OSError:
                        continue
                    out[os.path.relpath(os.path.join(d, f), self.pfad)] = (s.st_size, s.st_mtime_ns)
        return out

    def _schleife(self):
        zuletzt = None
        while not self.ende:
            self.los.wait()
            if self.ende:
                return
            self.los.clear()
            try:
                # Erst anfangen, wenn sich nichts mehr bewegt: sonst ist eine Kopie noch unterwegs
                b, seit = self.bild(), time.monotonic()
                while time.monotonic() - seit < self.ruhe and not self.ende:
                    time.sleep(self.ruhe / 4)
                    n = self.bild()
                    if n != b or self.offen:
                        b, seit = n, time.monotonic()
                if self.ende or any(UNFERTIG.search(x) for x in b):
                    continue  # ein Download läuft noch, sein Ende meldet sich von selbst
                self.runde(b)
                b = self.bild()
                if b != zuletzt:
                    zuletzt = b
                    self.fertig()
            except Exception:
                log.exception("Eingang")
            finally:
                self.laeuft = ""

    def runde(self, b):
        """Alles entpacken, auch Archive in Archiven."""
        gesehen = set()
        while not self.ende:
            ordner = {}
            for rel in b:
                d, _, n = rel.rpartition("/")
                ordner.setdefault(d, []).append(n)
            jobs = []
            for d, ns in ordner.items():
                for erster, alle, name in archive(sorted(ns)):
                    rel = f"{d}/{erster or alle[0]}".lstrip("/")
                    jobs.append((rel, tuple(b[f"{d}/{x}".lstrip("/")] for x in alle), d, erster, alle, name))
            self.fehler = {r: f for r, f in self.fehler.items() if any(j[0] == r and j[1] == f[0] for j in jobs)}
            jobs = [j for j in jobs if j[0] not in self.fehler and j[0] not in gesehen]
            if not jobs:
                return
            for rel, sig, d, erster, alle, name in jobs:
                gesehen.add(rel)
                self.laeuft = os.path.basename(rel)
                t = time.time()
                try:
                    if rel.count("/") >= TIEFE:
                        raise Fehler("Zu viele Archive ineinander")
                    ziel = entpacken(os.path.join(self.pfad, d), erster, alle, name)
                    log.info("Entpackt in %.0f s: %s nach %s", time.time() - t, rel, os.path.relpath(ziel, self.pfad))
                except Fehler as e:
                    self.fehler[rel] = (sig, str(e))
                    log.warning("Nicht entpackt: %s: %s", rel, e)
                except OSError as e:
                    self.fehler[rel] = (sig, f"Entpacken nicht möglich ({e.strerror})")
                    log.warning("Nicht entpackt: %s: %s", rel, e)
            b = self.bild()

    def stand(self):
        return dict(an=self.an, laeuft=self.laeuft, fehler=[[r, f[1]] for r, f in sorted(self.fehler.items())][:50])
