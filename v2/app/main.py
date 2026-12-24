"""PrintVault 2: Weboberfläche für eine geordnete 3D-Druck-Sammlung.

Der Dateiordner wird nur gelesen. Alles, was man in der Oberfläche ändert
(Einordnung, Name, Merkliste, eigenes Bild), steht in der eigenen Datenbank.
"""
import asyncio
import contextlib
import gzip
import hashlib
import heapq
import io
import json
import logging
import multiprocessing
import os
import re
import secrets
import shutil
import sqlite3
import threading
import time
import zipfile
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from urllib.parse import quote, unquote

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.exceptions import HTTPException
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.requests import ClientDisconnect
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

import bestand
import ki
import lernen
import scan
import telegram
from eingang import Eingang, annehmbar, frei, sauber
from teile import IMAGE, MESH, ext

FILES = os.getenv("FILES_DIR", "/files")
DATA = os.getenv("DATA_DIR", "/data")
EINGANG = os.getenv("EINGANG_DIR", "/eingang")
KERNE = int(os.getenv("VORSCHAU_KERNE", "2"))
ALLE = os.getenv("VORSCHAU_ALLE", "1") == "1"
STUNDEN = float(os.getenv("EINLESEN_STUNDEN", "24"))
HIER = os.path.dirname(os.path.abspath(__file__))
THUMBS, EIGENE = os.path.join(DATA, "vorschau"), os.path.join(DATA, "eigene")
log = logging.getLogger("printvault")

SCHEMA = """
CREATE TABLE IF NOT EXISTS datei(id INTEGER PRIMARY KEY AUTOINCREMENT, pfad TEXT UNIQUE NOT NULL, groesse INT, mtime INT, da INT DEFAULT 1);
CREATE TABLE IF NOT EXISTS modell(id INTEGER PRIMARY KEY AUTOINCREMENT, pfad TEXT UNIQUE NOT NULL, seit INT);
CREATE TABLE IF NOT EXISTS stand(modell INTEGER PRIMARY KEY, j TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS vorschau(datei INTEGER PRIMARY KEY, sig TEXT, ok INT, masse TEXT);
CREATE TABLE IF NOT EXISTS inhalt(datei INTEGER PRIMARY KEY, sig TEXT, h TEXT);
CREATE TABLE IF NOT EXISTS voll(datei INTEGER PRIMARY KEY, sig TEXT, h TEXT);
CREATE TABLE IF NOT EXISTS passt(k TEXT PRIMARY KEY);
"""
PROBE = 1 << 20


def pruefsumme(pfad, groesse, voll=False):
    """Prüfsumme des Inhalts. Über 8 MB reichen acht gleichmäßig verteilte Stichproben von je 1 MB, außer mit voll."""
    h = hashlib.blake2b(digest_size=16)
    with open(pfad, "rb") as f:
        if voll or groesse <= 8 * PROBE:
            while b := f.read(PROBE):
                h.update(b)
        else:
            for n in range(8):
                f.seek((groesse - PROBE) * n // 7)
                h.update(f.read(PROBE))
    return h.hexdigest()


class Lager:
    """Datenbank, eingelesene Modelle und die Warteschlange für Vorschaubilder."""

    def __init__(self):
        for d in (DATA, THUMBS, EIGENE):
            os.makedirs(d, exist_ok=True)
        self.sperre = threading.RLock()
        self.db = sqlite3.connect(os.path.join(DATA, "printvault2.db"), check_same_thread=False, isolation_level=None)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)
        if "seit" not in [r[1] for r in self.db.execute("PRAGMA table_info(modell)")]:
            self.db.execute("ALTER TABLE modell ADD COLUMN seit INT")
        self.dateien, self.modelle, self.vorschau, self.stand, self.art = {}, {}, {}, {}, {}
        self.version, self.liest, self.zuletzt, self.gesperrt = 0, False, 0, []
        self.heap, self.vorne, self.nr = [], {}, 0
        self.neu = threading.Condition()
        self.ende = False
        self.pakete, self.ids = {}, {}
        self.inhalt = {d: (sig, h) for d, sig, h in self.db.execute("SELECT datei, sig, h FROM inhalt")}
        self.voll = {d: (sig, h) for d, sig, h in self.db.execute("SELECT datei, sig, h FROM voll")}
        self.passt = {k for k, in self.db.execute("SELECT k FROM passt")}
        self.suche, self.sucht, self.gesucht, self._doppelt = threading.Event(), None, 0, (None, None)
        for d, sig, ok, m in self.db.execute("SELECT datei, sig, ok, masse FROM vorschau"):
            self.vorschau[d] = (sig, ok, json.loads(m) if m else None)
        for m, j in self.db.execute("SELECT modell, j FROM stand"):
            self.stand[m] = json.loads(j)

    # ---------- Einlesen
    def einlesen(self):
        with self.sperre:
            if self.liest:
                return
            self.liest = True
        try:
            t = time.time()
            funde, zu = scan.walk(FILES)
            if not funde:
                log.warning("Keine Dateien unter %s gefunden, alter Stand bleibt", FILES)
                self.gesperrt = zu
                return
            with self.sperre:
                self.db.execute("BEGIN")
                self.db.execute("UPDATE datei SET da=0")
                self.db.executemany("INSERT INTO datei(pfad,groesse,mtime) VALUES(?,?,?) ON CONFLICT(pfad) DO UPDATE SET groesse=excluded.groesse, mtime=excluded.mtime, da=1", funde)
                D = {i: (p, g, m) for i, p, g, m in self.db.execute("SELECT id,pfad,groesse,mtime FROM datei WHERE da=1")}
                self.db.execute("COMMIT")
            L = scan.modelle([(i, p, g) for i, (p, g, _) in sorted(D.items())])
            with self.sperre:
                self.db.execute("BEGIN")
                # Beim allerersten Einlesen ist alles „neu“, dann zählt das Datum der Dateien (siehe datieren)
                seit = int(t) if self.db.execute("SELECT 1 FROM modell LIMIT 1").fetchone() else None
                self.db.executemany("INSERT OR IGNORE INTO modell(pfad,seit) VALUES(?,?)", [(m["path"], seit) for m in L])
                ids = dict(self.db.execute("SELECT pfad,id FROM modell"))
                self.db.execute("COMMIT")
            self.datieren(L, D)
            self.ids = ids
            self.vergleichen(D, [m for m in L if m["path"].startswith("00_Eingang/") and not self.stand.get(ids[m["path"]], {}).get("c")])
            with self.sperre:
                seit = dict(self.db.execute("SELECT pfad,seit FROM modell"))
                art = {}
                for m in L:
                    m["i"], m["seit"] = ids[m["path"]], seit[m["path"]]
                    for p in m["parts"]:
                        if m["d"] == "SLA" and p["g"] in ("Köpfe", "Körper", "Beine"):
                            art[p["id"]] = "liegt"
                        elif p["g"] == "Bases":
                            art[p["id"]] = "base"
                self.dateien, self.modelle, self.art = D, {m["i"]: m for m in L}, art
                self.gesperrt, self.zuletzt = zu, int(time.time())
                self.einordnen()
                self.version += 1
            self.planen()
            log.info("%d Dateien, %d Modelle in %.1f s eingelesen", len(D), len(L), time.time() - t)
        except Exception:
            log.exception("Einlesen fehlgeschlagen")
        finally:
            self.liest = False
            self.suche.set()

    def datieren(self, L, D):
        """Modelle ohne Importdatum bekommen den Tag, an dem ihre Dateien auf dieser Platte angelegt wurden."""
        ohne = {p for p, in self.db.execute("SELECT pfad FROM modell WHERE seit IS NULL")}
        neu = []
        for m in L:
            if m["path"] not in ohne:
                continue
            zeit = []
            for f in [v[0] for p in m["parts"] for v in p["v"]] + list(m["img"]):
                with contextlib.suppress(OSError):
                    zeit.append(int(os.stat(os.path.join(FILES, D[f][0])).st_ctime))
            neu.append((min(zeit, default=int(time.time())), m["path"]))
        if neu:
            with self.sperre:
                self.db.execute("BEGIN")
                self.db.executemany("UPDATE modell SET seit=? WHERE pfad=?", neu)
                self.db.execute("COMMIT")

    def vergleichen(self, D, neu):
        """Prüfsummen für neue Dateien und für alles, was genauso groß ist. Der Rest kann nicht gleich sein."""
        groessen = {D[v[0]][1] for m in neu for p in m["parts"] for v in p["v"]} - {0}
        nach = {}
        for f, (_, g, _) in D.items():
            if g in groessen:
                nach.setdefault(g, []).append(f)
        for g, fs in nach.items():
            if len(fs) < 2:
                continue
            for f in fs:
                sig = f"{g}-{D[f][2]}"
                if self.inhalt.get(f, ("",))[0] == sig:
                    continue
                try:
                    h = pruefsumme(os.path.join(FILES, D[f][0]), g)
                except OSError as e:
                    log.info("Kein Vergleich für %s: %s", D[f][0], e)
                    continue
                with self.sperre:
                    self.inhalt[f] = (sig, h)
                    self.db.execute("INSERT OR REPLACE INTO inhalt VALUES(?,?,?)", (f, sig, h))

    # ---------- Doppeltes im Bestand
    def durchsuchen(self):
        """Prüfsummen für alles, was genauso groß ist wie etwas anderes. Große Dateien mit gleicher Stichprobe werden ganz gelesen.

        Läuft neben dem Einlesen her und hört auf, sobald es einen neuen Stand gibt. True, wenn alles verglichen ist.
        """
        with self.sperre:
            D, fs = self.dateien, [v[0] for m in self.modelle.values() for p in m["parts"] for v in p["v"]]
        sig = lambda f: f"{D[f][1]}-{D[f][2]}"

        def rechnen(L, wo, tabelle, voll):
            L = [f for f in L if wo.get(f, ("",))[0] != sig(f)]
            alle, da = sum(D[f][1] if voll else min(D[f][1], 8 * PROBE) for f in L), 0
            for f in L:
                if self.ende or self.liest or self.dateien is not D:
                    return False
                self.sucht = [int(voll), da, alle]
                da += D[f][1] if voll else min(D[f][1], 8 * PROBE)
                try:
                    h = pruefsumme(os.path.join(FILES, D[f][0]), D[f][1], voll)
                except OSError as e:
                    log.info("Kein Vergleich für %s: %s", D[f][0], e)
                    continue
                with self.sperre:
                    if self.liest or self.dateien is not D:
                        return False
                    wo[f] = (sig(f), h)
                    self.db.execute(f"INSERT OR REPLACE INTO {tabelle} VALUES(?,?,?)", (f, sig(f), h))
            return True

        def mehrfach(L, wert):
            z = {}
            for f in L:
                z.setdefault(wert(f), []).append(f)
            return [f for k, g in z.items() if k is not None and len(g) > 1 for f in g]
        gleich_gross = mehrfach(fs, lambda f: D[f][1] or None)
        if not rechnen(gleich_gross, self.inhalt, "inhalt", False):
            return False
        gross = [f for f in gleich_gross if D[f][1] > 8 * PROBE and self.inhalt.get(f, ("",))[0] == sig(f)]
        return rechnen(mehrfach(gross, lambda f: (D[f][1], self.inhalt[f][1])), self.voll, "voll", True)

    def sucher(self):
        while not self.ende:
            self.suche.wait()
            if self.ende:
                return
            self.suche.clear()
            t = time.time()
            try:
                if self.durchsuchen():
                    self.gesucht = int(time.time())
                    log.info("Bestand in %.0f s auf Doppeltes geprüft", time.time() - t)
            except Exception:
                log.exception("Doppelte suchen")
            finally:
                self.sucht = None

    def doppeltes(self):
        """Ergebnis für die Oberfläche. Was noch unter „Zu klären“ steht, wird dort verglichen."""
        with self.sperre:
            stand = (self.version, len(self.inhalt), len(self.voll), self.gesucht)
            if self._doppelt[0] == stand:
                return self._doppelt[1]
            M = {}
            for m in self.modelle.values():
                if (self.stand.get(m["i"], {}).get("c") or m["c"]) == "?":
                    continue
                M[m["i"]] = L = []
                for f in [v[0] for p in m["parts"] for v in p["v"]]:
                    rel, g, t = self.dateien[f]
                    sig, h = (self.inhalt if g <= 8 * PROBE else self.voll).get(f, ("", None))
                    L.append((f, rel[len(m["path"]):].lstrip("/") or os.path.basename(rel), g, h if sig == f"{g}-{t}" else None))
            d = bestand.auswerten(M, {i: self.modelle[i]["seit"] or 0 for i in M})
            self._doppelt = (stand, d)
            return d

    def bestand_stand(self):
        d = self.doppeltes()
        return dict(sucht=self.sucht, fertig=self.gesucht, offen=sum(x["k"] not in self.passt for x in d["ganz"] + d["kopien"]))

    def einordnen(self):
        """Neues im Eingang mit dem vergleichen, was schon einsortiert ist."""
        namen, mid = {}, {}
        for m in self.modelle.values():
            for p in m["parts"]:
                for v in p["v"]:
                    mid[v[0]] = m["i"]
            for f in m["img"]:
                mid[f] = m["i"]
        for f, i in mid.items():
            namen.setdefault(i, []).append(self.dateien[f][0][len(self.modelle[i]["path"]):].lstrip("/") or os.path.basename(self.dateien[f][0]))
        neu = [m for m in self.modelle.values() if m["path"].startswith("00_Eingang/") and not self.stand.get(m["i"], {}).get("c")]
        for m in self.modelle.values():
            m["vor"], m["doppelt"] = None, None
        if not neu:
            return
        name = lambda f: os.path.basename(self.dateien[f][0]).lower()

        def kenn(f):
            _, g, t = self.dateien[f]
            sig, h = self.inhalt.get(f, ("", ""))
            return (g, h if sig == f"{g}-{t}" else name(f))
        wo = {}
        for f, i in mid.items():
            wo.setdefault(kenn(f), {}).setdefault(i, set()).add(name(f))
        frisch = {m["i"] for m in neu}
        bsp = []
        for m in self.modelle.values():
            z = self.stand.get(m["i"], {})
            c, g = z.get("c") or m["c"], z["g"] if "g" in z else m["g"]
            if c not in ("?", "Druckplatten") and m["i"] in namen:
                bsp.append(((c, g or "Sonstiges"), lernen.woerter(m, namen[m["i"]])))
        lerner = lernen.Lerner(bsp)
        for m in neu:
            fs = [v[0] for p in m["parts"] for v in p["v"]]
            z, fehlt = {}, []
            for f in fs:
                da = {i: nn for i, nn in wo[kenn(f)].items() if i != m["i"] and (i not in frisch or i < m["i"])}
                if not da:
                    fehlt.append(os.path.basename(self.dateien[f][0]))
                for i, nn in da.items():
                    gleich, benannt = z.setdefault(i, (set(), set()))
                    gleich.add(f)
                    if name(f) in nn:
                        benannt.add(f)
            if fs and len(fs) - len(fehlt) >= .5 * len(fs):
                # Nur Modelle nennen, die etwas beitragen. Bei Gleichstand zuerst Einsortiertes, dann gleiche Namen.
                wer, belegt = [], set()
                for i in sorted(z, key=lambda i: (len(z[i][0]), i not in frisch, len(z[i][1])), reverse=True):
                    if not z[i][0] <= belegt:
                        wer.append(i)
                        belegt |= z[i][0]
                m["doppelt"] = {"von": len(fs), "da": len(fs) - len(fehlt), "neu": sorted(fehlt)[:50], "wo": [[i, len(z[i][0])] for i in wer[:4]], "orte": len(wer)}
            c, g, s1, s2, gut = lerner.fragen(lernen.woerter(m, namen.get(m["i"], [])))
            # Ein aufgeteiltes Paket gibt weiter, wohin es schon einsortiert war
            paket = self.stand.get(self.ids.get("/".join(m["path"].split("/")[:2])), {}) if m["path"].count("/") > 1 else {}
            if paket.get("c") and not m["doppelt"] and "auto" not in self.stand.get(m["i"], {}):
                art = paket.get("g") or "Sonstiges"
                if art == "Sonstiges" and gut and c == paket["c"] and s2 >= .5:
                    art = g
                self.setzen(m["i"], {"c": paket["c"], "g": art, "auto": int(time.time()), "vt": "Aus dem Paket übernommen"})
                continue
            if not gut or s1 < .7:
                continue
            warum = "Erkannt an: " + ", ".join(gut)
            if s2 >= SICHER and not m["doppelt"] and "auto" not in self.stand.get(m["i"], {}):
                self.setzen(m["i"], {"c": c, "g": g, "auto": int(time.time()), "vt": warum})
            else:
                m["vor"] = ([c, g if s2 >= .5 else "Sonstiges"], ("" if s1 >= .9 else "Unsicher. ") + warum)

    # ---------- Vorschaubilder
    def sig(self, f):
        p, g, m = self.dateien[f]
        return f"{g}-{m}-{self.art.get(f, '')}"

    def fertig(self, f):
        v = self.vorschau.get(f)
        return v if v and f in self.dateien and v[0] == self.sig(f) else None

    def zeichenbar(self, f):
        return f in self.dateien and ext(self.dateien[f][0]) in MESH | IMAGE | {"ctb", "goo"}

    def planen(self):
        heap = []
        for m in self.modelle.values():
            for f in m["cover"]:
                heap.append((0, m["i"], f))
            for f in m["img"]:
                heap.append((1, m["i"], f))
            if ALLE:
                heap += [(2, m["i"], p["id"]) for p in m["parts"]]
        heap = [h for h in heap if self.zeichenbar(h[2]) and not self.fertig(h[2])]
        heapq.heapify(heap)
        with self.neu:
            self.heap = heap
            self.neu.notify_all()

    def vor(self, f):
        with self.neu:
            self.nr += 1
            self.vorne[f] = self.nr
            self.neu.notify_all()

    def _naechste(self, laeuft):
        while self.vorne:
            f = max(self.vorne, key=self.vorne.get)  # zuletzt angesehen zuerst
            del self.vorne[f]
            if f not in laeuft and self.zeichenbar(f) and not self.fertig(f):
                return f
        while self.heap:
            f = heapq.heappop(self.heap)[2]
            if f not in laeuft and self.zeichenbar(f) and not self.fertig(f):
                return f
        return None

    def arbeiter(self):
        import render
        kontext = multiprocessing.get_context("spawn")
        neu = lambda: ProcessPoolExecutor(KERNE, mp_context=kontext, initializer=os.nice, initargs=(15,), max_tasks_per_child=200)
        pool, laeuft = neu(), {}
        while not self.ende:
            with self.neu:
                while len(laeuft) < KERNE and not self.ende:
                    f = self._naechste({x[0] for x in laeuft.values()})
                    if f is None:
                        break
                    s = self.sig(f)
                    try:
                        job = pool.submit(render.vorschau, os.path.join(FILES, self.dateien[f][0]), self.bild(f), self.art.get(f, ""))
                    except BrokenProcessPool:
                        self.vorne[f] = 0
                        pool = neu()
                        continue
                    laeuft[job] = (f, s)
                if not laeuft:
                    self.neu.wait(5)
                    continue
            fertig = [j for j in laeuft if j.done()]
            if not fertig:
                time.sleep(.05)
            for j in fertig:
                f, s = laeuft.pop(j)
                masse, ok = None, 1
                try:
                    masse = j.result()
                except BrokenProcessPool:
                    # Einer der Prozesse ist abgestürzt (meist zu wenig Speicher): einzeln nochmal, dann aufgeben
                    pool = neu()
                    if self.absturz.get(f, 0) < 1:
                        self.absturz[f] = self.absturz.get(f, 0) + 1
                        self.vor(f)
                        continue
                    ok = 0
                except Exception as e:
                    log.info("Kein Bild für %s: %s", self.dateien.get(f, ("?",))[0], e)
                    ok = 0
                with self.sperre:
                    self.vorschau[f] = (s, ok, masse)
                    self.db.execute("INSERT OR REPLACE INTO vorschau VALUES(?,?,?,?)", (f, s, ok, json.dumps(masse) if masse else None))
        pool.shutdown(wait=False, cancel_futures=True)

    absturz = {}

    def bild(self, f):
        d = os.path.join(THUMBS, f"{f // 1000:03d}")
        os.makedirs(d, exist_ok=True)
        return os.path.join(d, f"{f}.webp")

    # ---------- Daten für die Oberfläche
    def modell_json(self, m):
        z = self.stand.get(m["i"], {})
        c = z.get("cover")
        cover = c if c == "eigen" or c in self.dateien else None
        return dict(i=m["i"], n=z.get("n") or z.get("kn") or m["n"], on=m["n"], ki=z.get("ki", 0), c=z.get("c") or m["c"], g=z["g"] if "g" in z else m["g"], by=m["by"] or z.get("kb", ""), d=z.get("d") or m["d"],
                    f=m["f"], b=m["size"], s=m["s"], u=m["u"], x=m["x"], t=z["t"] if "t" in z else z.get("kt", []), o=m["path"], p=len(m["parts"]),
                    cv=cover if isinstance(cover, int) and self.zeichenbar(cover) else 0, eigen=z.get("eigen", 0) if cover == "eigen" else 0,
                    std=[f for f in m["cover"] if self.zeichenbar(f)], img=m["img"], w=z.get("w", 0), k=z.get("k", 0), v=z.get("v") or (m.get("vor") or [None])[0],
                    vt=z.get("vt") or (m.get("vor") or ["", ""])[1], a=z.get("auto", 0) if z.get("c") else 0, ab=m["seit"] or 0, dp=m.get("doppelt"), e=int(m["path"].startswith("00_Eingang/")))

    def teile_json(self, m):
        return [[p["id"], p["n"], p["g"], p["fig"], [[f, e, s, g] for f, e, s, g in p["v"]], (self.vorschau.get(p["id"]) or (0, 0, None))[2]] for p in m["parts"]]

    def fortschritt(self):
        c = [f for m in self.modelle.values() for f in m["cover"] if self.zeichenbar(f)]
        t = [p["id"] for m in self.modelle.values() for p in m["parts"] if self.zeichenbar(p["id"])]
        return dict(eingang=E.stand() if E else {"an": False}, telegram=T.stand() if T else {"an": False}, ki=K.stand() if K else {"an": False}, version=self.version, liest=self.liest, zuletzt=self.zuletzt, gesperrt=self.gesperrt[:50], bestand=self.bestand_stand(), dateien=len(self.dateien),
                    cover=[sum(1 for f in c if self.fertig(f)), len(c)], teile=[sum(1 for f in t if self.fertig(f)), len(t)])

    def setzen(self, i, neu):
        with self.sperre:
            z = {**self.stand.get(i, {}), **neu}
            z = {k: v for k, v in z.items() if v is not None}
            self.stand[i] = z
            self.db.execute("INSERT OR REPLACE INTO stand VALUES(?,?)", (i, json.dumps(z, ensure_ascii=False)))
            self.version += 1


L: Lager = None
E: Eingang = None
T: telegram.Telegram = None
K: ki.Benenner = None
SICHER = .93  # ab dieser nachgemessenen Trefferquote wird ohne Rückfrage einsortiert


def js(req, daten):
    b = json.dumps(daten, ensure_ascii=False, separators=(",", ":")).encode()
    h = {"Cache-Control": "no-store"}
    if len(b) > 2000 and "gzip" in req.headers.get("accept-encoding", ""):
        b, h["Content-Encoding"] = gzip.compress(b, 5), "gzip"
    return Response(b, media_type="application/json", headers=h)


def modell(req):
    m = L.modelle.get(req.path_params["i"])
    if not m:
        raise HTTPException(404, "Modell nicht gefunden")
    return m


async def nur_json(req):
    # Nur echte JSON-Anfragen annehmen: fremde Webseiten können so nichts ändern
    if req.headers.get("content-type", "").split(";")[0] != "application/json":
        raise HTTPException(415, "JSON erwartet")
    try:
        d = await req.json()
    except ValueError:
        raise HTTPException(400, "Ungültiges JSON")
    if not isinstance(d, dict):
        raise HTTPException(400, "Objekt erwartet")
    return d


def bibliothek(req):
    with L.sperre:  # nicht mitten im Einlesen antworten
        d = dict(version=L.version, m=[L.modell_json(m) for m in L.modelle.values()])
    return js(req, d)


def alle_teile(req):
    return js(req, {str(m["i"]): L.teile_json(m) for m in L.modelle.values() if len(m["parts"]) > 1 or m["parts"]})


def status(req):
    return js(req, L.fortschritt())


def bild(req):
    f = req.path_params["f"]
    if not L.zeichenbar(f):
        raise HTTPException(404)
    v = L.fertig(f)
    if v and v[1] and os.path.exists(L.bild(f)):
        return FileResponse(L.bild(f), media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})
    if v and not v[1]:
        return Response(status_code=404, headers={"Cache-Control": "no-store"})
    if v:  # Bilddatei fehlt, obwohl sie fertig war
        L.vorschau.pop(f, None)
    L.vor(f)
    return Response(status_code=503, headers={"Retry-After": "4", "Cache-Control": "no-store"})


def eigenes_bild(req):
    p = os.path.join(EIGENE, f"{modell(req)['i']}.webp")
    if not os.path.exists(p):
        raise HTTPException(404)
    return FileResponse(p, media_type="image/webp", headers={"Cache-Control": "private, max-age=86400"})


FELDER = {"n": str, "c": str, "g": str, "d": str, "vt": str, "w": int, "k": int, "t": list, "v": list, "cover": (int, str)}


async def aendern(req):
    m, d = modell(req), await nur_json(req)
    for k, v in d.items():
        if k not in FELDER or not (v is None or isinstance(v, FELDER[k])):
            raise HTTPException(400, f"Feld {k} geht nicht")
        if len(json.dumps(v)) > 2000:
            raise HTTPException(400, f"Feld {k} ist zu lang")
        if isinstance(v, list) and not all(isinstance(x, str) for x in v):
            raise HTTPException(400, f"Feld {k} braucht Texte")
    if isinstance(d.get("cover"), int) and not L.dateien.get(d["cover"], ("",))[0].startswith(m["path"]):
        raise HTTPException(400, "Bild gehört nicht zum Modell")
    if isinstance(d.get("cover"), str) and d["cover"] != "eigen":
        raise HTTPException(400, "Unbekanntes Bild")
    await run_in_threadpool(L.setzen, m["i"], d)
    return js(req, L.modell_json(m))


async def foto(req):
    m = modell(req)
    if not req.headers.get("content-type", "").startswith("image/") or req.headers.get("x-printvault") != "1":
        raise HTTPException(415, "Bild erwartet")
    b = bytearray()
    async for s in req.stream():
        b += s
        if len(b) > 40_000_000:
            raise HTTPException(413, "Bild ist zu groß")

    def rechnen():
        import render
        r = render._foto(io.BytesIO(bytes(b)))
        r.convert("RGB").save(os.path.join(EIGENE, f"{m['i']}.webp"), "WEBP", quality=86)
        L.setzen(m["i"], {"cover": "eigen", "eigen": int(time.time())})
    try:
        await run_in_threadpool(rechnen)
    except (OSError, ValueError):
        raise HTTPException(400, "Das Bild lässt sich nicht lesen")
    return js(req, L.modell_json(m))


async def neu_einlesen(req):
    await nur_json(req)
    if not L.liest:
        threading.Thread(target=L.einlesen, daemon=True).start()
    E.fehler.clear()
    E.los.set()
    return JSONResponse({"ok": True})


async def hochladen(req):
    """Eine Datei in den Eingang legen. Namen stehen prozentkodiert in den Kopfzeilen."""
    if req.headers.get("x-printvault") != "1":
        raise HTTPException(415)
    if not E.an:
        raise HTTPException(409, "Der Eingang ist noch nicht verbunden")
    name, ordner = (unquote(req.headers.get(k, "")) for k in ("x-name", "x-ordner"))
    name = sauber(name)
    if not annehmbar(name):
        raise HTTPException(400, f"Mit „{name}“ kann PrintVault nichts anfangen")
    if int(req.headers.get("content-length") or 0) + 5_000_000_000 > shutil.disk_usage(EINGANG).free:
        raise HTTPException(507, "Der Speicherplatz reicht nicht")
    tmp = os.path.join(EINGANG, ".hochladen-" + secrets.token_hex(4))
    E.offen += 1
    try:
        f = await run_in_threadpool(open, tmp, "wb")
        try:
            async for x in req.stream():
                await run_in_threadpool(f.write, x)
        finally:
            await run_in_threadpool(f.close)
        soll = req.headers.get("content-length")
        if soll and os.path.getsize(tmp) != int(soll):
            raise HTTPException(400, "Die Datei kam nicht vollständig an")
        d = EINGANG
        if ordner:
            d = os.path.join(EINGANG, sauber(ordner))
            os.makedirs(d, exist_ok=True)
        ziel = frei(os.path.join(d, name))
        os.rename(tmp, ziel)
        for p, r in ((d, 0o777), (ziel, 0o666)):
            with contextlib.suppress(OSError):
                os.chmod(p, r)
                os.chown(p, 99, 100)
    except ClientDisconnect:
        raise HTTPException(400, "Abgebrochen")
    finally:
        E.offen -= 1
        with contextlib.suppress(FileNotFoundError):
            os.unlink(tmp)
        E.los.set()
    return JSONResponse({"ok": True})


def doppelte(req):
    d = L.doppeltes()
    return js(req, {**d, "passt": sorted(L.passt & {x["k"] for x in d["ganz"] + d["kopien"]})})


async def doppelte_passt(req):
    """Merken, dass etwas Doppeltes so bleiben soll. An den Dateien ändert sich nichts."""
    d = await nur_json(req)
    k = d.get("k")
    if not isinstance(k, str) or not re.fullmatch(r"m\d+-\d+|k\d+-[0-9a-f]{10}", k):
        raise HTTPException(400, "Unbekannter Eintrag")

    def merken():
        with L.sperre:
            if d.get("passt"):
                L.passt.add(k)
                L.db.execute("INSERT OR IGNORE INTO passt VALUES(?)", (k,))
            else:
                L.passt.discard(k)
                L.db.execute("DELETE FROM passt WHERE k=?", (k,))
    await run_in_threadpool(merken)
    return js(req, L.bestand_stand())


async def telegram_tun(req):
    d = await nur_json(req)
    if not E.an:
        raise HTTPException(409, "Der Eingang ist noch nicht verbunden")
    try:
        return js(req, await T.tun(req.path_params["was"], d))
    except telegram.Fehler as e:
        raise HTTPException(400, str(e))


async def ki_tun(req):
    d = await nur_json(req)
    try:
        return js(req, await run_in_threadpool(K.tun, req.path_params["was"], d))
    except ki.Fehler as e:
        raise HTTPException(400, str(e))


async def doppelt(req):
    """Ein Modell aus dem Eingang nach 00_Eingang/_Duplikate legen oder zurückholen. Gelöscht wird nichts."""
    d = await nur_json(req)
    if not E.an:
        raise HTTPException(409, "Der Eingang ist noch nicht verbunden")
    ab = os.path.join(EINGANG, "_Duplikate")
    if d.get("zurueck"):
        n, ziel = d["zurueck"], d.get("ziel")
        if not (isinstance(n, str) and isinstance(ziel, str) and n == os.path.basename(n) and n not in ("", ".", "..")):
            raise HTTPException(400, "Ungültiger Name")
        teile = ziel.split("/")
        if any(t in ("", ".", "..") or t.startswith(".") for t in teile) or os.path.lexists(os.path.join(EINGANG, ziel)):
            raise HTTPException(400, "Ungültiges Ziel")
        von, nach = os.path.join(ab, n), os.path.join(EINGANG, ziel)
    else:
        m = L.modelle.get(d.get("modell"))
        if not m or not m["path"].startswith("00_Eingang/"):
            raise HTTPException(400, "Das geht nur mit Neuem aus dem Eingang")
        ziel = m["path"].split("/", 1)[1]
        os.makedirs(ab, exist_ok=True)
        von, nach = os.path.join(EINGANG, ziel), frei(os.path.join(ab, os.path.basename(ziel)))
    try:
        await run_in_threadpool(os.rename, von, nach)
    except OSError:
        raise HTTPException(409, "Der Ordner lässt sich nicht verschieben")
    await run_in_threadpool(L.einlesen)
    return JSONResponse({"name": os.path.basename(nach), "ziel": ziel})


# ---------- Laden
def anhang(name):
    return {"Content-Disposition": "attachment; filename*=UTF-8''" + quote(name)}


def voller_pfad(f):
    if f not in L.dateien:
        raise HTTPException(404, "Datei nicht gefunden")
    p = os.path.join(FILES, L.dateien[f][0])
    if not os.path.isfile(p):
        raise HTTPException(404, "Die Datei liegt nicht mehr an ihrem Platz")
    return p


def datei(req):
    p = voller_pfad(req.path_params["f"])
    return FileResponse(p, media_type="application/octet-stream", headers=anhang(os.path.basename(p)))


async def paket(req):
    """Auswahl merken und eine Adresse zum Laden zurückgeben."""
    d = await nur_json(req)
    m = L.modelle.get(d.get("modell"))
    ids = d.get("dateien")
    if not m:
        raise HTTPException(404, "Modell nicht gefunden")
    if ids is None:
        ids = [i for i, (p, _, _) in L.dateien.items() if p == m["path"] or p.startswith(m["path"] + "/")]
    if not isinstance(ids, list) or not ids or not all(isinstance(i, int) and i in L.dateien and (L.dateien[i][0] + "/").startswith(m["path"] + "/") for i in ids):
        raise HTTPException(400, "Auswahl passt nicht zum Modell")
    if len(ids) == 1:
        return JSONResponse({"url": f"laden/{ids[0]}/{quote(os.path.basename(L.dateien[ids[0]][0]))}"})
    k = secrets.token_urlsafe(9)
    jetzt = time.time()
    L.pakete = {a: b for a, b in L.pakete.items() if jetzt - b[2] < 86400}
    name = re.sub(r'[\\/:*?"<>|]+', " ", L.modell_json(m)["n"]).strip() or "Modell"
    L.pakete[k] = (m["path"], ids, jetzt, name)
    return JSONResponse({"url": f"paket/{k}/{quote(name)}.zip"})


class Strom(io.RawIOBase):
    """Nimmt auf, was zipfile schreibt, damit es gleich weitergereicht werden kann."""

    def __init__(self):
        self.b, self.n = bytearray(), 0

    def writable(self):
        return True

    def write(self, x):
        self.b += x
        self.n += len(x)
        return len(x)

    def tell(self):
        return self.n

    def nimm(self):
        b, self.b = bytes(self.b), bytearray()
        return b


def zip_strom(liste):
    s = Strom()
    fehlt = []
    with zipfile.ZipFile(s, "w", zipfile.ZIP_STORED) as z:
        for voll, innen in liste:
            try:
                q = open(voll, "rb")
            except OSError:
                fehlt.append(innen)
                continue
            with q:
                info = zipfile.ZipInfo.from_file(voll, innen, strict_timestamps=False)
                with z.open(info, "w", force_zip64=True) as ziel:
                    while x := q.read(1 << 20):
                        ziel.write(x)
                        yield s.nimm()
            yield s.nimm()
        if fehlt:
            z.writestr("NICHT LESBAR.txt", "Diese Dateien konnten nicht gelesen werden:\n" + "\n".join(fehlt))
    yield s.nimm()


def paket_laden(req):
    p = L.pakete.get(req.path_params["k"])
    if not p:
        raise HTTPException(404, "Diese Auswahl ist abgelaufen, bitte noch einmal laden")
    w, ids, _, name = p
    liste = [(os.path.join(FILES, L.dateien[i][0]), L.dateien[i][0][len(w):].lstrip("/") or os.path.basename(w)) for i in ids if i in L.dateien]
    return StreamingResponse(zip_strom(liste), media_type="application/zip", headers=anhang(name + ".zip"))


def start(req):
    # Fassung an die Dateien hängen, sonst zeigt Safari nach einem Update noch die alte Oberfläche
    with open(os.path.join(HIER, "static", "index.html"), encoding="utf-8") as f:
        html = f.read()
    for n in ("app.js", "style.css"):
        with open(os.path.join(HIER, "static", n), "rb") as f:
            html = html.replace(f"static/{n}", f"static/{n}?v={hashlib.sha1(f.read()).hexdigest()[:10]}")
    return Response(html, media_type="text/html", headers={"Cache-Control": "no-cache"})


async def fehler(req, e):
    return JSONResponse({"fehler": e.detail}, status_code=e.status_code)


@contextlib.asynccontextmanager
async def leben(app):
    global L, E, T, K
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    logging.getLogger("httpx2").setLevel(logging.WARNING)
    L = Lager()
    threading.Thread(target=L.arbeiter, daemon=True).start()
    threading.Thread(target=L.sucher, daemon=True).start()

    def neues():
        while L.liest:
            time.sleep(.5)
        L.einlesen()
    E = Eingang(EINGANG, neues)
    T = telegram.Telegram(DATA, E)
    T.start()
    K = ki.Benenner(DATA, L)
    K.start()

    async def takt():
        while True:
            await run_in_threadpool(L.einlesen)
            E.los.set()
            await asyncio.sleep(max(STUNDEN, .1) * 3600)
    t = asyncio.create_task(takt())
    yield
    t.cancel()
    await T.ende()
    L.ende = E.ende = K.ende = True
    E.los.set()
    K.los.set()
    L.suche.set()
    with L.neu:
        L.neu.notify_all()


app = Starlette(lifespan=leben, exception_handlers={HTTPException: fehler}, routes=[
    Route("/", start),
    Route("/api/bibliothek", bibliothek),
    Route("/api/teile", alle_teile),
    Route("/api/status", status),
    Route("/api/modell/{i:int}", aendern, methods=["POST"]),
    Route("/api/modell/{i:int}/foto", foto, methods=["POST"]),
    Route("/api/einlesen", neu_einlesen, methods=["POST"]),
    Route("/api/hochladen", hochladen, methods=["POST"]),
    Route("/api/doppelt", doppelt, methods=["POST"]),
    Route("/api/doppelte", doppelte),
    Route("/api/doppelte", doppelte_passt, methods=["POST"]),
    Route("/api/telegram/{was}", telegram_tun, methods=["POST"]),
    Route("/api/ki/{was}", ki_tun, methods=["POST"]),
    Route("/api/paket", paket, methods=["POST"]),
    Route("/bild/{f:int}.webp", bild),
    Route("/eigen/{i:int}.webp", eigenes_bild),
    Route("/laden/{f:int}/{name}", datei),
    Route("/paket/{k}/{name}", paket_laden),
    Mount("/static", StaticFiles(directory=os.path.join(HIER, "static"))),
])
