"""Benennen über die Claude-API, mit einem nachgestellten Server. Es geht nichts ins Netz."""
import json
import os
import stat
import sys
import time

import httpx2
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from test_server import stl  # noqa: E402

KEY = "sk-ant-api03-" + "x" * 40


class Api:
    """Merkt sich die Anfragen und antwortet wie die API."""

    def __init__(self):
        self.anfragen, self.fehler = [], None
        self.antwort = {"name": "Ork-Boss mit Kettenaxt", "stichwoerter": ["Ork", "Kettenaxt", "ork", "Boss, groß"], "kuenstler": "MrModulork"}
        self.ende = "end_turn"

    def __call__(self, req):
        if self.fehler:
            code, typ, text = self.fehler
            return httpx2.Response(code, json={"type": "error", "error": {"type": typ, "message": text}})
        if req.url.path.startswith("/v1/models/"):
            return httpx2.Response(200, json={"type": "model", "id": "claude-opus-5-6", "display_name": "x", "created_at": "2026-01-01T00:00:00Z"})
        self.anfragen.append(json.loads(req.content))
        return httpx2.Response(200, json={"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-6", "stop_reason": self.ende, "stop_sequence": None,
                                          "content": [{"type": "thinking", "thinking": "", "signature": "s"}, {"type": "text", "text": json.dumps(self.antwort)}],
                                          "usage": {"input_tokens": 1000, "output_tokens": 100}})


def warte(f, s=20):
    ende = time.time() + s
    while time.time() < ende:
        if x := f():
            return x
        time.sleep(.05)
    raise AssertionError("Nichts passiert")


@pytest.fixture
def pv(tmp_path, monkeypatch):
    import anthropic
    import ki
    import main
    from starlette.testclient import TestClient
    api = Api()
    monkeypatch.setattr(ki, "TAKT", .1)
    monkeypatch.setattr(ki.Benenner, "client", lambda self, k: anthropic.Anthropic(
        api_key=k, max_retries=0, http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(api))))
    for o in ("Miniaturen/Orks/_t_me_kanal ork_boss_v2 (MrModulork 2025-11)", "Miniaturen/Orks/Eigener Name", "Miniaturen/Eigene Figuren (Familie)/Oma"):
        d = tmp_path / "files" / o
        d.mkdir(parents=True)
        (d / "Kopf.stl").write_bytes(stl())
    for k, v in dict(FILES=str(tmp_path / "files"), DATA=str(tmp_path / "data"), THUMBS=str(tmp_path / "data/v"), EIGENE=str(tmp_path / "data/e"), KERNE=1).items():
        monkeypatch.setattr(main, k, v)
    with TestClient(main.app) as c:
        warte(lambda: c.get("/api/status").json()["dateien"])
        c.api, c.daten = api, tmp_path / "data"
        c.modell = lambda teil: next(m for m in c.get("/api/bibliothek").json()["m"] if teil in m["o"])
        c.ki = lambda: c.get("/api/status").json()["ki"]
        yield c


def test_ablauf(pv):
    # Ohne Schlüssel passiert nichts
    assert pv.post("/api/ki/alle", json={}).status_code == 400 and not pv.ki()["an"]
    assert pv.post("/api/ki/schluessel", json={"schluessel": "sk-ant-admin01-" + "x" * 40}).status_code == 400
    pv.post(f"/api/modell/{pv.modell('Eigener')['i']}", json={"n": "Mein Name"})
    r = pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    assert r.status_code == 200 and KEY not in r.text and KEY not in pv.get("/api/status").text
    assert stat.S_IMODE(os.stat(pv.daten / "ki" / "schluessel").st_mode) == 0o600
    # Der Bestand wartet, bis man es ausdrücklich will
    time.sleep(.5)
    assert not pv.api.anfragen
    pv.post("/api/ki/alle", json={})
    warte(lambda: pv.ki()["offen"] == 0)
    m = pv.modell("ork_boss")
    assert (m["n"], m["t"], m["by"]) == ("Ork-Boss mit Kettenaxt", ["Ork", "Kettenaxt", "Boss groß"], "MrModulork")
    assert m["o"].endswith("_t_me_kanal ork_boss_v2 (MrModulork 2025-11)") and m["on"] == "Ork boss v2"
    e = pv.modell("Eigener")
    assert e["n"] == "Mein Name" and "Kettenaxt" in e["t"]
    # Familie bleibt zu Hause
    o = pv.modell("Oma")
    assert o["n"] == "Oma" and not o["ki"] and len(pv.api.anfragen) == 2 and "Oma" not in json.dumps(pv.api.anfragen)
    assert pv.post("/api/ki/modell", json={"modell": o["i"]}).status_code == 400
    inhalt = pv.api.anfragen[0]["messages"][0]["content"]
    assert inhalt[0]["type"] == "image" and "Kopf.stl" in inhalt[-1]["text"]
    assert pv.ki()["kosten"] == pytest.approx(2 * (1000 * 4 + 100 * 20) / 1e6)


def test_von_hand_und_neu(pv):
    pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    i = pv.modell("Eigener")["i"]
    pv.post(f"/api/modell/{i}", json={"n": "Mein Name", "t": ["Regal"]})
    pv.post("/api/ki/modell", json={"modell": i})
    warte(lambda: pv.modell("Eigener")["ki"])
    m = pv.modell("Eigener")
    assert m["n"] == "Ork-Boss mit Kettenaxt" and {"Regal", "Ork"} <= set(m["t"])
    # Zurück zum Originalnamen, danach leeren: wieder der Vorschlag
    assert pv.post(f"/api/modell/{i}", json={"n": m["on"]}).json()["n"] == "Eigener Name"
    assert pv.post(f"/api/modell/{i}", json={"n": None}).json()["n"] == "Ork-Boss mit Kettenaxt"


def test_guthaben_leer_und_unbrauchbar(pv):
    pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    pv.api.fehler = (400, "invalid_request_error", "Your credit balance is too low to access the Anthropic API.")
    pv.post("/api/ki/alle", json={})
    assert "Guthaben" in warte(lambda: pv.ki()["hinweis"])
    assert pv.ki()["offen"] == 2 and pv.ki()["pech"] == 0
    # Nach dem Aufladen weiter. Abgelehnte Antworten lassen den Namen stehen und halten den Rest nicht auf
    pv.api.fehler, pv.api.ende = None, "refusal"
    pv.post("/api/ki/alle", json={})
    warte(lambda: pv.ki()["pech"] == 2)
    assert pv.modell("ork_boss")["n"] == "Ork boss v2" and not pv.ki()["hinweis"]


def test_neues_von_selbst(pv, tmp_path):
    pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    time.sleep(1.1)
    d = tmp_path / "files" / "00_Eingang" / "xyz_123"
    d.mkdir(parents=True)
    (d / "a.stl").write_bytes(stl(3))
    pv.post("/api/einlesen", json={})
    warte(lambda: any("xyz_123" in m["o"] and m["ki"] for m in pv.get("/api/bibliothek").json()["m"]), 45)
    assert len(pv.api.anfragen) == 1 and pv.ki()["offen"] == 2


def test_falscher_schluessel_und_trennen(pv):
    pv.api.fehler = (401, "authentication_error", "invalid x-api-key")
    r = pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    assert r.status_code == 400 and "stimmt nicht" in r.json()["fehler"] and not (pv.daten / "ki").exists()
    pv.api.fehler = None
    pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    assert not pv.post("/api/ki/trennen", json={}).json()["an"] and not (pv.daten / "ki").exists()


def test_modellwahl(pv):
    pv.post("/api/ki/schluessel", json={"schluessel": KEY})
    assert pv.post("/api/ki/einstellen", json={"modell": "claude-sonnet-5-6"}).json()["modell"] == "claude-sonnet-5-6"
    assert pv.post("/api/ki/einstellen", json={"modell": "gibt-es-nicht"}).json()["modell"] == "claude-sonnet-5-6"
    pv.post("/api/ki/modell", json={"modell": pv.modell("Eigener")["i"]})
    warte(lambda: pv.ki()["anzahl"])
    assert pv.api.anfragen[0]["model"] == "claude-sonnet-5-6" and pv.ki()["kosten"] == pytest.approx((1000 * 2 + 100 * 10) / 1e6)


def test_viele_dateien_gekuerzt():
    import ki
    m = {"path": "00_Eingang/Paket/Set", "c": "?", "g": "", "by": ""}
    t = ki.beschreibung(m, [f"Teile/{n:04}.stl" for n in range(500)], {}, [])
    assert t.count("\n- ") == ki.DATEIEN and "500 Dateien" in t and "Liegt im Paket: Paket" in t
