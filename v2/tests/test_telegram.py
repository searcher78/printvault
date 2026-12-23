import asyncio
import json
import os
import stat
import sys
import threading
import time
from types import SimpleNamespace as N

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import telegram  # noqa: E402
from telegram import Fehler, Telegram, gruppen, lesen, titel  # noqa: E402

HASH = "0123456789abcdef" * 2


class MessageMediaPhoto:
    pass


class MessageMediaDocument:
    def __init__(self, inhalt):
        self.inhalt = inhalt


def bild(i, text="", album=None, quelle="A"):
    return N(id=i, media=MessageMediaPhoto(), file=None, message=text, fwd_from=N(from_id=quelle), grouped_id=album)


def datei(i, name, inhalt=b"x", text="", album=None, quelle="A"):
    return N(id=i, media=MessageMediaDocument(inhalt), file=N(name=name, size=len(inhalt), ext=os.path.splitext(name)[1]), message=text,
             fwd_from=N(from_id=quelle), grouped_id=album)


def text(i, t, weiter=True):
    return N(id=i, media=None, file=None, message=t, fwd_from=N(from_id="A") if weiter else None, grouped_id=None)


def ordnen(*m):
    fertig, rest = gruppen([x for x in map(lesen, m) if x])
    return [([x["id"] for x in g], n, o) for g, n, o in fertig], [x["id"] for x in rest]


def test_titel():
    assert titel(["🔥🔥 Ork Warboss (75mm) 🔥\n#orks @kanalname"]) == "Ork Warboss (75mm)"
    assert titel(["Join https://t.me/abc\n@abcdef\n#tag\nSpace Marine Captain"]) == "Space Marine Captain"
    assert titel(["🔥", "12345"]) == ""


def test_gruppen():
    # Bild mit Namen, dann Dateien; zwei Beiträge auf einmal weitergeleitet
    assert ordnen(bild(1, "Ork Boss"), datei(2, "a.rar"), datei(3, "b.rar"), bild(4, "Elf"), datei(5, "c.zip")) == ([([1, 2, 3], "Ork Boss", True), ([4, 5], "Elf", True)], [])
    # Bild steht hinten
    assert ordnen(datei(1, "a.rar"), bild(2, "Ork"), datei(3, "b.rar"), bild(4, "Elf")) == ([([1, 2], "Ork", True), ([3, 4], "Elf", True)], [])
    # Album bleibt zusammen, ein Bild allein wartet
    assert ordnen(bild(1, "Ork", 7), bild(2, "", 7), datei(3, "a.7z")) == ([([1, 2, 3], "Ork", True)], [])
    assert ordnen(bild(1, "Ork")) == ([], [1])
    # Ohne Bild: jedes Archiv für sich, Teile zusammen, lose Dateien in einen Ordner
    assert ordnen(datei(1, "Ork.part1.rar"), datei(2, "Ork.part2.rar"), datei(3, "Elf.zip")) == ([([1, 2], "Ork", False), ([3], "Elf", False)], [])
    assert ordnen(datei(1, "kopf_1.stl"), datei(2, "kopf_2.stl")) == ([([1, 2], "Kopf", True)], [])
    assert ordnen(datei(1, "Kill_Squad_t_me_KANAL_aka.zip")) == ([([1], "Kill Squad", False)], [])
    # Verschiedene Quellen gehören nicht zusammen, eigene Texte und Fremdes zählen nicht
    assert ordnen(bild(1, "Ork"), datei(2, "a.zip", quelle="A"), datei(3, "b.zip", quelle="B")) == ([([1, 2], "Ork", True), ([3], "B", False)], [])
    assert ordnen(text(1, "⬇️ 35 %", False), datei(2, "x.exe")) == ([], [])
    assert ordnen(text(1, "Ork Boss"), datei(2, "a.zip")) == ([([1, 2], "Ork Boss", True)], [])


class PhoneCodeInvalidError(Exception):
    pass


class SessionPasswordNeededError(Exception):
    pass


class FileReferenceExpiredError(Exception):
    pass


class Falsch:
    """Spielt Telegram: ein Kanal, abbrechende Downloads, Zwei-Schritt-Passwort."""
    post, abbruch, bearbeitet, verlangt, drin = {}, [], {}, [], False

    def __init__(self, sitzung, api_id, api_hash):
        self.an = False
        with open(sitzung + ".session", "w") as f:
            f.write("geheim")

    async def connect(self): self.an = True
    async def disconnect(self): self.an = False
    def is_connected(self): return self.an
    async def is_user_authorized(self): return Falsch.drin
    async def log_out(self): Falsch.drin = False
    async def send_code_request(self, tel): return N(type=None)
    def add_event_handler(self, *a): pass

    async def sign_in(self, tel=None, code=None, password=None):
        if password == "pw":
            Falsch.drin = True
        elif password or code != "12345":
            raise PhoneCodeInvalidError("12345 geheim")
        else:
            raise SessionPasswordNeededError

    async def iter_dialogs(self):
        yield N(entity=N(broadcast=True, creator=False, title="PrintVault", id=1))
        yield N(entity=N(broadcast=True, creator=True, title="PrintVault", id=77, access_hash=5, username=None))

    async def iter_messages(self, k, min_id, reverse):
        assert k.channel_id == 77 and reverse
        for i in sorted(self.post):
            if i > min_id:
                yield self.post[i]

    async def get_messages(self, k, ids): return [self.post.get(i) for i in ids]

    async def send_message(self, k, t, silent, reply_to=None):
        i = max(self.post, default=0) + 1
        self.post[i] = text(i, t, False)
        self.bearbeitet[reply_to] = [t]
        self.post[i].antwort = reply_to
        return self.post[i]

    async def edit_message(self, k, i, t): self.bearbeitet[self.post[i].antwort].append(t)
    async def download_media(self, m, file): return b"jpg"

    async def iter_download(self, medium, offset, request_size):
        self.verlangt.append(offset)
        b = medium.inhalt
        for n, o in enumerate(range(offset, len(b), request_size)):
            if n and self.abbruch:
                raise self.abbruch.pop()
            yield b[o:o + request_size]


@pytest.fixture
def eingang(tmp_path, monkeypatch):
    for k, v in dict(post={}, abbruch=[], bearbeitet={}, verlangt=[], drin=False).items():
        setattr(Falsch, k, v)
    monkeypatch.setattr(telegram, "RUHE", .1)
    monkeypatch.setattr(telegram, "PAUSEN", (0,))
    monkeypatch.setattr(telegram, "RESERVE", 0)
    (tmp_path / "ein").mkdir()
    return N(an=True, pfad=str(tmp_path / "ein"), fehler={}, los=threading.Event())


async def bis(f, zeit=8):
    t = time.monotonic()
    while not f():
        assert time.monotonic() - t < zeit
        await asyncio.sleep(.02)


async def angemeldet(tmp_path, eingang):
    t = Telegram(str(tmp_path / "data"), eingang, Falsch)
    await t.tun("code", {"api_id": " 12345 ", "api_hash": HASH, "telefon": "0171 2345678"})
    assert t.telefon == "+491712345678"
    await t.tun("anmelden", {"code": "12 345"})
    await t.tun("passwort", {"passwort": "pw"})
    return t


def zustand(t): return [a["zustand"] for a in t.stand_["auftraege"]]


def test_anmelden(tmp_path, eingang, caplog):
    async def lauf():
        t = Telegram(str(tmp_path / "data"), eingang, Falsch)
        for falsch in ({"api_id": "x"}, {"api_id": "12345", "api_hash": "kurz"}, {"api_id": "12345", "api_hash": HASH, "telefon": "12"}, {}):
            with pytest.raises(Fehler):
                await t.tun("code", falsch)
        with pytest.raises(Fehler):
            await t.tun("anmelden", {"code": "12345"})
        s = await t.tun("code", {"api_id": 12345, "api_hash": HASH, "telefon": "+491712345678"})
        assert s["schritt"] == "code"
        with pytest.raises(Fehler, match="Code stimmt nicht"):
            await t.tun("anmelden", {"code": "99999"})
        assert (await t.tun("anmelden", {"code": "12345"}))["schritt"] == "passwort"
        assert not os.path.exists(tmp_path / "data/telegram/zugang.json")
        s = await t.tun("passwort", {"passwort": "pw"})
        assert s["schritt"] == "an"
        o = tmp_path / "data/telegram"
        assert stat.S_IMODE(o.stat().st_mode) == 0o700 and all(stat.S_IMODE(x.stat().st_mode) == 0o600 for x in o.iterdir())
        await bis(lambda: t.stand()["link"])
        alles = json.dumps(t.stand()) + caplog.text
        assert not any(x in alles for x in (HASH, "geheim", "12345678", "pw\""))
        s = await t.tun("trennen", {})
        assert s["schritt"] == "aus" and not Falsch.drin and [x.name for x in o.iterdir()] == ["stand.json"]
    caplog.set_level("DEBUG")
    asyncio.run(lauf())


def test_laden_mit_abbruch(tmp_path, eingang):
    gross = os.urandom(telegram.STUECK * 3 + 100)

    async def lauf():
        t = await angemeldet(tmp_path, eingang)
        await bis(lambda: t.stand_.get("willkommen"))
        Falsch.abbruch = [FileReferenceExpiredError(), ConnectionError()]
        Falsch.post |= {10: bild(10, "Ork Boss"), 11: datei(11, "ork.rar", gross)}
        t.wach.set()
        await bis(lambda: zustand(t) == ["geladen"])
        assert Falsch.verlangt == [0, telegram.STUECK, telegram.STUECK * 2]  # macht weiter, wo es aufgehört hat
        o = os.path.join(eingang.pfad, "Ork Boss")
        assert sorted(os.listdir(o)) == ["Bild 1.jpg", "ork.rar"] and open(o + "/ork.rar", "rb").read() == gross
        assert eingang.los.is_set() and os.listdir(eingang.pfad) == ["Ork Boss"]
        # Der Eingang meldet einen Fehler, danach klappt es doch
        eingang.fehler["Ork Boss/ork.rar"] = ((), "Es fehlt ein Teil")
        t.wach.set()
        await bis(lambda: "Es fehlt ein Teil" in Falsch.bearbeitet[10][-1])
        eingang.fehler.clear()
        os.unlink(o + "/ork.rar")
        t.wach.set()
        await bis(lambda: zustand(t) == ["fertig"])
        assert Falsch.bearbeitet[10][-1].startswith("✅")
        await t.ende()
        # Nach einem Neustart wird nichts doppelt geladen
        n = len(Falsch.verlangt)
        t = Telegram(str(tmp_path / "data"), eingang, Falsch)
        t.start()
        await asyncio.sleep(.5)
        assert t.schritt == "an" and len(t.stand_["auftraege"]) == 1 and len(Falsch.verlangt) == n
        await t.ende()
    asyncio.run(lauf())


def test_neustart_mittendrin_und_nachgereicht(tmp_path, eingang):
    async def lauf():
        t = await angemeldet(tmp_path, eingang)
        await bis(lambda: t.stand_.get("willkommen"))
        Falsch.post |= {10: bild(10, "Riese"), 11: datei(11, "r.part1.rar", b"1" * 50)}
        t.wach.set()
        await bis(lambda: zustand(t) == ["geladen"])
        # Zweiter Teil kommt später und gehört in denselben Ordner
        Falsch.post[20] = datei(20, "r.part2.rar", b"2" * 50)
        t.wach.set()
        await bis(lambda: zustand(t) == ["geladen", "geladen"])
        assert sorted(os.listdir(eingang.pfad + "/Riese")) == ["Bild 1.jpg", "r.part1.rar", "r.part2.rar"]
        # Abgeschaltet, während ein Auftrag läuft
        await t.ende()
        a = t.stand_["auftraege"][1]
        a.update(zustand="laedt")
        t.merken()
        t = Telegram(str(tmp_path / "data"), eingang, Falsch)
        t.start()
        await bis(lambda: zustand(t)[1] == "geladen")
        # Im Kanal gelöscht, bevor es losging: abgesagt
        await t.ende()
        t.stand_["auftraege"][1].update(zustand="wartet")
        del Falsch.post[20]
        t.start()
        await bis(lambda: len(t.stand_["auftraege"]) == 1)
        assert not [x for x in os.listdir(eingang.pfad) if x.startswith(".")]
        await t.ende()
    asyncio.run(lauf())


def test_platz_und_abgemeldet(tmp_path, eingang, monkeypatch):
    monkeypatch.setattr(telegram, "VERSUCHE", 2)
    monkeypatch.setattr(telegram, "RESERVE", 10 ** 18)

    async def lauf():
        t = await angemeldet(tmp_path, eingang)
        await bis(lambda: t.stand_.get("willkommen"))
        Falsch.post[10] = datei(10, "Elf.zip", b"z" * 9)
        t.wach.set()
        await bis(lambda: zustand(t) == ["fehler"])
        assert "Speicherplatz" in t.stand()["auftraege"][0]["grund"] and os.listdir(eingang.pfad) == []
        Falsch.post[11] = datei(11, "Zwerg.zip", b"y" * 9)
        t.wach.set()
        await bis(lambda: zustand(t) == ["fehler", "fehler"])
        await t.tun("weg", {"nr": 2})  # verworfen bleibt verworfen
        t.wach.set()
        await asyncio.sleep(.3)
        assert [a["name"] for a in t.stand()["auftraege"]] == ["Elf.zip"]
        monkeypatch.setattr(telegram, "RESERVE", 0)
        await t.tun("nochmal", {"nr": 1})
        await bis(lambda: zustand(t) == ["geladen"])
        assert os.listdir(eingang.pfad) == ["Elf.zip"]
        Falsch.drin = False  # in Telegram unter „Geräte“ beendet
        t.wach.set()
        await bis(lambda: t.schritt == "aus")
        assert "neu verbinden" in t.hinweis and not os.path.exists(tmp_path / "data/telegram/zugang.json")
    asyncio.run(lauf())


def test_schnittstelle(tmp_path, monkeypatch):
    from starlette.testclient import TestClient

    import main
    (tmp_path / "f/00_Eingang").mkdir(parents=True)
    for k, v in {"FILES": "f", "DATA": "d", "THUMBS": "d/v", "EIGENE": "d/e", "EINGANG": "f/00_Eingang"}.items():
        monkeypatch.setattr(main, k, str(tmp_path / v))
    with TestClient(main.app) as c:
        assert c.get("/api/status").json()["telegram"]["schritt"] == "aus"
        assert c.post("/api/telegram/code", content="{}").status_code == 415
        r = c.post("/api/telegram/code", json={"api_id": "1"})
        assert r.status_code == 400 and "api_id" in r.json()["fehler"]
        assert c.post("/api/telegram/quatsch", json={}).status_code == 400
