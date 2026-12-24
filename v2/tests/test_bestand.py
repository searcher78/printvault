import os
import sys
import time

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import bestand  # noqa: E402


def werte(modelle, seit=None):
    """modelle: {id: {Pfad: Inhalt}}"""
    n, M = 0, {}
    for i, fs in modelle.items():
        M[i] = []
        for rel, h in fs.items():
            n += 1
            M[i].append((n, rel, 100, h))
    return bestand.auswerten(M, seit or {})


def test_namen():
    k = bestand.ohne_kopie
    assert k("Kopf - Copy (3).stl") == k("kopf.stl") == k("Kopf(2).stl") == k("Kopf - Kopie.stl")
    assert k("A_B.stl") == k("a b.stl") != k("a b.3mf")
    assert k("kopf 1.stl") != k("kopf 2.stl") and k("Photocopy.stl")[0] == "photocopy"


def test_ganzes_modell():
    r = werte({1: {"a.stl": "a", "b.stl": "b"}, 2: {"x/a2.stl": "a", "x/b.stl": "b", "c.stl": "c"}, 3: {"d.stl": "d"}, 4: {"e.stl": "d"}}, {3: 10, 4: 20})
    assert [(x["a"], x["b"], x["da"], x["von"], x["g"]) for x in r["ganz"]] == [(1, 2, 2, 2, 200), (4, 3, 1, 1, 100)]
    assert not r["kopien"] and not r["teile"]


def test_gemeinsame_teile_sind_nicht_doppelt():
    r = werte({1: {"a.stl": "a", "b.stl": "b", "waffe.stl": "w"}, 2: {"c.stl": "c", "d.stl": "d", "waffe.stl": "w"}})
    assert not r["ganz"] and not r["kopien"] and r["teile"] == [[[1, 2], 1, 100]]


def test_kopien_im_modell():
    r = werte({1: {"kopf.stl": "k", "kopf - Copy.stl": "k", "Waffen/a.stl": "a", "Waffen/b.stl": "b", "Waffen (1)/a.stl": "a", "Waffen (1)/b.stl": "b"}})
    (x,) = r["kopien"]
    assert x["ordner"] == [["Waffen (1)", "Waffen", 2]] and x["dateien"] == [["kopf.stl", "kopf - Copy.stl"]] and x["g"] == 300
    # Varianten mit eigenen Namen sind keine Kopien
    r = werte({1: {"bike 1.stl": "k", "bike 2.stl": "k"}})
    assert not r["kopien"] and r["teile"] == [[[1], 1, 100]]


def test_mit_und_ohne_stuetzen_bleiben():
    r = werte({1: {"Supported/a.stl": "a", "Supported/b.stl": "b", "Unsupported/a.stl": "a", "Unsupported/b.stl": "b"}})
    assert r == {"ganz": [], "kopien": [], "teile": []}


def test_server(tmp_path, monkeypatch):
    """Vergleich im Hintergrund, große Dateien werden ganz gelesen, „Soll so bleiben“ übersteht einen Neustart."""
    from starlette.testclient import TestClient

    import main
    f = tmp_path / "files"
    gross = bytes(range(256)) * 4096 * 9
    fast = bytearray(gross)
    fast[(len(gross) - main.PROBE) // 7 + main.PROBE + 5] ^= 1  # liegt zwischen zwei Stichproben
    fast = bytes(fast)
    assert main.PROBE * 8 < len(gross)
    for p, b in {"Miniaturen/Orks/Boss/a.stl": b"a" * 500, "Funktional/Haus/Boss Kopie/b.stl": b"a" * 500, "Funktional/Haus/Halter/h.stl": b"b" * 500,
                 "Miniaturen/Orks/Riese/r.stl": gross, "Miniaturen/Orks/Riese 2/r.stl": gross, "Miniaturen/Orks/Fast Riese/r.stl": fast,
                 "_Prüfen/Unklar/a.stl": b"a" * 500}.items():
        (f / p).parent.mkdir(parents=True, exist_ok=True)
        (f / p).write_bytes(b)
    for k, v in {"FILES": f, "DATA": tmp_path / "d", "THUMBS": tmp_path / "d/v", "EIGENE": tmp_path / "d/e", "EINGANG": tmp_path / "nein"}.items():
        monkeypatch.setattr(main, k, str(v))

    def warten(c):
        for _ in range(100):
            b = c.get("/api/status").json()["bestand"]
            if b["fertig"] and not b["sucht"]:
                return b
            time.sleep(.1)
        raise AssertionError("Der Vergleich wird nicht fertig")

    def paare(c):
        n = {m["i"]: m["n"] for m in c.get("/api/bibliothek").json()["m"]}
        d = c.get("/api/doppelte").json()
        return {frozenset((n[x["a"]], n[x["b"]])): x["k"] for x in d["ganz"]}, d["passt"]
    assert main.pruefsumme(f / "Miniaturen/Orks/Riese/r.stl", len(gross)) == main.pruefsumme(f / "Miniaturen/Orks/Fast Riese/r.stl", len(gross))
    with TestClient(main.app) as c:
        assert warten(c)["offen"] == 2
        p, passt = paare(c)
        assert set(p) == {frozenset(("Boss", "Boss Kopie")), frozenset(("Riese", "Riese 2"))} and not passt
        k = p[frozenset(("Riese", "Riese 2"))]
        assert c.post("/api/doppelte", json={"k": "x", "passt": True}).status_code == 400
        assert c.post("/api/doppelte", json={"k": k, "passt": True}).json()["offen"] == 1
    with TestClient(main.app) as c:
        assert warten(c)["offen"] == 1 and paare(c)[1] == [k]
        assert c.post("/api/doppelte", json={"k": k, "passt": False}).json()["offen"] == 2
    assert (f / "Miniaturen/Orks/Riese 2/r.stl").exists()
