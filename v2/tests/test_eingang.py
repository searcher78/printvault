import os
import shutil
import subprocess
import sys
import threading
import time
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import eingang  # noqa: E402
from eingang import Eingang, archive, sauber  # noqa: E402

DATEN = os.path.join(os.path.dirname(__file__), "daten")
brauch7z = pytest.mark.skipif(not shutil.which("7z"), reason="7-Zip fehlt")


def lauf(p):
    e = Eingang.__new__(Eingang)
    e.pfad, e.laeuft, e.fehler, e.ende = str(p), "", {}, False
    e.runde(e.bild())
    return e, sorted(e.bild())


def packe(p, dateien):
    with zipfile.ZipFile(p, "w") as z:
        for n, d in dateien.items():
            z.writestr(n, d)


def test_baende():
    L = archive(["a.part1.rar", "a.part2.rar", "b.rar", "b.r00", "b.r01", "c.7z.001", "c.7z.002", "d.part2.rar", "e.zip", "f.3mf"])
    assert {(x[0], len(x[1]), x[2]) for x in L} == {("a.part1.rar", 2, "a"), ("b.rar", 3, "b"), ("c.7z.001", 2, "c"), (None, 1, "d"), ("e.zip", 1, "e")}


def test_sauber():
    assert sauber("../../etc/passwd") == "etc passwd"
    assert sauber(".versteckt.stl") == "versteckt.stl"
    assert len(sauber("ä" * 300 + ".stl").encode()) <= 150 and sauber("ä" * 300 + ".stl").endswith(".stl")


@brauch7z
def test_rar_mehrteilig(tmp_path):
    for n in os.listdir(DATEN):
        shutil.copy(os.path.join(DATEN, n), tmp_path)
    e, da = lauf(tmp_path)
    assert not e.fehler and da == ["probe/Supported/Kopf.stl", "probe/lies.txt"]
    assert os.path.getsize(tmp_path / "probe/Supported/Kopf.stl") == 9000


@brauch7z
def test_fehlender_band_bleibt_liegen(tmp_path):
    for n in ("probe.part1.rar", "probe.part2.rar"):
        shutil.copy(os.path.join(DATEN, n), tmp_path)
    e, da = lauf(tmp_path)
    assert list(e.fehler) == ["probe.part1.rar"] and da == ["probe.part1.rar", "probe.part2.rar"]
    assert not [x for x in os.listdir(tmp_path) if x.startswith(".")]
    # Der fehlende Teil kommt nach
    shutil.copy(os.path.join(DATEN, "probe.part3.rar"), tmp_path)
    e.runde(e.bild())
    assert not e.fehler and sorted(e.bild()) == ["probe/Supported/Kopf.stl", "probe/lies.txt"]


@brauch7z
def test_zip_im_zip_und_muell(tmp_path):
    packe(tmp_path / "Supported.zip", {"a.stl": "x" * 50})
    innen = (tmp_path / "Supported.zip").read_bytes()
    os.unlink(tmp_path / "Supported.zip")
    packe(tmp_path / "archive.zip", {"Drache/Supported.zip": innen, "Drache/bild.jpg": "j", "__MACOSX/._x": "m", "Drache/.DS_Store": "m"})
    with zipfile.ZipFile(tmp_path / "archive.zip") as z:
        assert any("MACOSX" in n for n in z.namelist())
    e, da = lauf(tmp_path)
    assert not e.fehler and da == ["Drache/Supported/a.stl", "Drache/bild.jpg"]


@brauch7z
def test_boese_archive(tmp_path):
    ein = tmp_path / "ein"
    ein.mkdir()
    packe(ein / "raus.zip", {"../../geflohen.stl": "x", "ok.stl": "y"})
    lauf(ein)
    assert not list(tmp_path.glob("geflohen*")) and os.listdir(tmp_path) == ["ein"]
    # Verknüpfungen nach draußen
    os.symlink("/etc/passwd", tmp_path / "l.stl")
    subprocess.run(["7z", "a", "-tzip", "-snl", str(ein / "link.zip"), "l.stl"], cwd=tmp_path, capture_output=True, check=True)
    lauf(ein)
    assert not [x for x in ein.rglob("*") if x.is_symlink()]


@brauch7z
def test_kaputt_und_passwort(tmp_path):
    packe(tmp_path / "gut.zip", {"a.stl": os.urandom(5000)})
    b = (tmp_path / "gut.zip").read_bytes()
    (tmp_path / "halb.zip").write_bytes(b[:3000])
    (tmp_path / "bit.zip").write_bytes(b[:2000] + b"\0\1\2\3" + b[2004:])
    (tmp_path / "a.stl").write_text("geheim")
    subprocess.run(["7z", "a", "-pgeheim", str(tmp_path / "pw.7z"), "a.stl"], cwd=tmp_path, capture_output=True, check=True)
    e, da = lauf(tmp_path)
    assert set(e.fehler) == {"halb.zip", "bit.zip", "pw.7z"} and "Passwort" in e.fehler["pw.7z"][1]
    assert "Passwort" not in e.fehler["halb.zip"][1] + e.fehler["bit.zip"][1]
    assert {"halb.zip", "bit.zip", "pw.7z", "gut/a.stl"} <= set(da) and "gut.zip" not in da


@brauch7z
def test_schon_vorhandener_name(tmp_path):
    (tmp_path / "Set").mkdir()
    (tmp_path / "Set" / "alt.stl").write_text("alt")
    packe(tmp_path / "Set.zip", {"neu.stl": "neu"})
    _, da = lauf(tmp_path)
    assert da == ["Set (2)/neu.stl", "Set/alt.stl"]


@brauch7z
def test_wenig_platz(tmp_path, monkeypatch):
    packe(tmp_path / "a.zip", {"a.stl": "x"})
    monkeypatch.setattr(eingang, "RESERVE", 10 ** 18)
    e, da = lauf(tmp_path)
    assert da == ["a.zip"] and "Speicherplatz" in e.fehler["a.zip"][1]


def test_ablauf(tmp_path, monkeypatch):
    """Hochladen, einlesen, automatisch einordnen, doppelt erkennen und zur Seite legen."""
    from starlette.testclient import TestClient

    import main
    f = tmp_path / "files"
    for i in range(45):
        for p in (f"Miniaturen/Orks/Ork Boss {i}/Supported/ork_kopf_{i}.stl", f"Funktional/Haushalt/Halter {i}/halter {i}.3mf"):
            (f / p).parent.mkdir(parents=True, exist_ok=True)
            (f / p).write_bytes(b"\0" * (300 + i))
    (f / "00_Eingang").mkdir()
    monkeypatch.setattr(main, "FILES", str(f))
    monkeypatch.setattr(main, "DATA", str(tmp_path / "d"))
    monkeypatch.setattr(main, "THUMBS", str(tmp_path / "d/v"))
    monkeypatch.setattr(main, "EIGENE", str(tmp_path / "d/e"))
    monkeypatch.setattr(main, "EINGANG", str(f / "00_Eingang"))
    alt = main.Eingang
    monkeypatch.setattr(main, "Eingang", lambda p, w: alt(p, w, ruhe=.2))
    with TestClient(main.app) as c:
        def hoch(name, daten, ordner="", **k):
            return c.post("/api/hochladen", content=daten, headers={"X-Printvault": "1", "X-Name": name, "X-Ordner": ordner, **k})
        assert c.post("/api/hochladen", content=b"x", headers={"X-Name": "a.stl"}).status_code == 415
        assert hoch("a.exe", b"x").status_code == 400
        assert hoch("ork%20kopf.stl", b"\1" * 999, "Ork%20Trupp%2F..").status_code == 200
        assert hoch("ork_kopf_3.stl", b"\0" * 303, "Nochmal").status_code == 200

        def neu():
            return {m["o"]: m for m in c.get("/api/bibliothek").json()["m"] if m["e"]}
        for _ in range(60):
            if len(neu()) == 2:
                break
            time.sleep(.1)
        n = neu()
        assert set(n) == {"00_Eingang/Ork Trupp", "00_Eingang/Nochmal"}
        o = n["00_Eingang/Ork Trupp"]
        assert (o["c"], o["g"]) == ("Miniaturen", "Orks") and o["a"]
        d = n["00_Eingang/Nochmal"]
        assert d["c"] == "?" and (d["dp"]["da"], d["dp"]["von"]) == (1, 1)
        assert next(m["n"] for m in c.get("/api/bibliothek").json()["m"] if m["i"] == d["dp"]["wo"][0][0]) == "Ork Boss 3"
        # Rückgängig bleibt rückgängig
        c.post(f"/api/modell/{o['i']}", json={"c": None, "g": None})
        main.L.einlesen()
        assert neu()["00_Eingang/Ork Trupp"]["c"] == "?"
        r = c.post("/api/doppelt", json={"modell": d["i"]}).json()
        assert set(neu()) == {"00_Eingang/Ork Trupp"} and (f / "00_Eingang/_Duplikate/Nochmal/ork_kopf_3.stl").exists()
        assert c.post("/api/doppelt", json={"zurueck": "..", "ziel": "x"}).status_code == 400
        assert c.post("/api/doppelt", json={"zurueck": "Nochmal", "ziel": "../../x"}).status_code == 400
        assert c.post("/api/doppelt", json={"zurueck": r["name"], "ziel": r["ziel"]}).status_code == 200
        assert len(neu()) == 2
        alt_i = next(m["i"] for m in c.get("/api/bibliothek").json()["m"] if not m["e"])
        assert c.post("/api/doppelt", json={"modell": alt_i}).status_code == 400


def test_gleicher_inhalt(tmp_path, monkeypatch):
    """Umbenanntes wird am Inhalt erkannt, gleicher Name und gleiche Größe allein reichen nicht."""
    import main
    f = tmp_path / "files"
    gross = bytes(range(256)) * 4096 * 9  # 9 MB, also mit Stichproben
    anders = bytearray(gross)
    anders[-5] ^= 1
    for p, b in {
        "Miniaturen/Orks/Boss/kopf.stl": b"a" * 500, "Miniaturen/Orks/Boss/arm.stl": b"b" * 700, "Miniaturen/Orks/Riese/riese.stl": gross,
        "00_Eingang/Umbenannt/x1.stl": b"a" * 500, "00_Eingang/Umbenannt/x2.stl": b"b" * 700,
        "00_Eingang/Nur Name/kopf.stl": b"c" * 500, "00_Eingang/Nur Name/arm.stl": b"d" * 700,
        "00_Eingang/Grosse Kopie/y.stl": gross, "00_Eingang/Riese neu/riese.stl": bytes(anders),
    }.items():
        (f / p).parent.mkdir(parents=True, exist_ok=True)
        (f / p).write_bytes(b)
    for k, v in {"FILES": f, "DATA": tmp_path / "d", "THUMBS": tmp_path / "d/v", "EIGENE": tmp_path / "d/e"}.items():
        monkeypatch.setattr(main, k, str(v))
    lager = main.Lager()
    lager.einlesen()
    wer = lambda d: d and (lager.modelle[d["wo"][0][0]]["n"], d["da"], d["von"], d["neu"])
    dp = lambda: {m["path"].split("/")[1]: wer(m["doppelt"]) for m in lager.modelle.values() if m["path"].startswith("00_Eingang/")}
    assert dp() == {"Umbenannt": ("Boss", 2, 2, []), "Nur Name": None, "Grosse Kopie": ("Riese", 1, 1, []), "Riese neu": None}
    # Beim zweiten Mal wird nichts erneut gelesen, nur Geändertes
    # (nur der eigene Thread zählt: Hintergrundarbeit aus dem Test davor kann noch auslaufen)
    gelesen, ich = [], threading.get_ident()
    echt = main.pruefsumme
    monkeypatch.setattr(main, "pruefsumme", lambda p, g: (threading.get_ident() == ich and gelesen.append(p)) or echt(p, g))
    lager.einlesen()
    assert not gelesen
    (f / "00_Eingang/Nur Name/kopf.stl").write_bytes(b"a" * 500)
    os.utime(f / "00_Eingang/Nur Name/kopf.stl", (1, 1))
    lager.einlesen()
    assert len(gelesen) == 1 and dp()["Nur Name"] == ("Boss", 1, 2, ["arm.stl"])


def test_importdatum(tmp_path, monkeypatch):
    """Alter Bestand bekommt das Dateidatum, Neues den Zeitpunkt des Einlesens, und beides bleibt danach stehen."""
    import sqlite3

    import main
    f = tmp_path / "files"
    (f / "Miniaturen/Orks/Alt").mkdir(parents=True)
    (f / "Miniaturen/Orks/Alt/a.stl").write_bytes(b"a" * 90)
    for k, v in {"FILES": f, "DATA": tmp_path / "d", "THUMBS": tmp_path / "d/v", "EIGENE": tmp_path / "d/e"}.items():
        monkeypatch.setattr(main, k, str(v))
    (tmp_path / "d").mkdir()
    with sqlite3.connect(tmp_path / "d/printvault2.db") as db:  # Datenbank der Fassung ohne Datum
        db.execute("CREATE TABLE modell(id INTEGER PRIMARY KEY AUTOINCREMENT, pfad TEXT UNIQUE NOT NULL)")
        db.execute("INSERT INTO modell(id,pfad) VALUES(7,'Miniaturen/Orks/Alt')")
    db.close()
    lager = main.Lager()
    echt = time.time
    monkeypatch.setattr(main.time, "time", lambda: echt() + 5000)
    lager.einlesen()
    alt = lager.modelle[7]["seit"]
    assert abs(alt - echt()) < 60
    (f / "Miniaturen/Orks/Neu").mkdir()
    (f / "Miniaturen/Orks/Neu/b.stl").write_bytes(b"b" * 80)
    lager.einlesen()
    zeit = lambda: {m["n"]: lager.modell_json(m)["ab"] for m in lager.modelle.values()}
    z = zeit()
    assert z["Alt"] == alt and abs(z["Neu"] - echt() - 5000) < 60
    monkeypatch.setattr(main.time, "time", lambda: echt() + 90000)
    (f / "Miniaturen/Orks/Alt/c.stl").write_bytes(b"c" * 70)
    lager.einlesen()
    assert zeit() == z
