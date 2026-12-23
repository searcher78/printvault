"""Telegram: Dateien aus einem eigenen privaten Kanal in den Eingang laden.

Gelesen wird nur der eine Kanal, den PrintVault nach der Anmeldung selbst anlegt. Die Sitzung ist
ein voller Zugang zum Telegram-Konto: Sie liegt nur in DATA/telegram (Rechte 0700) und wird weder
über die Schnittstelle noch im Protokoll ausgegeben. Dasselbe gilt für Schlüssel, Code und Passwort.
"""
import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import time

from eingang import BAND, NICHTSSAGEND, RESERVE, _freigeben, annehmbar, archive, frei, sauber
from scan import anzeigename
from teile import IMAGE, ext

log = logging.getLogger("printvault")
STUECK = 512 * 1024
RUHE = 6            # so lange muss im Kanal nichts Neues kommen, dann gilt eine Weiterleitung als vollständig
BILD_WARTET = 300   # ein Bild ohne Datei wartet so lange auf die Datei dazu
PAUSEN = (10, 60, 300, 900, 3600)
VERSUCHE = 24
KANAL = "PrintVault"
WILLKOMMEN = ("Leite Beiträge mit Miniaturen hierher weiter, am besten Bild und Datei zusammen. PrintVault lädt sie in den Eingang. "
              "Den Stand siehst du als Antwort unter dem Beitrag.")
OFFEN = ("wartet", "laedt", "ablegen")


class Fehler(Exception):
    """Eine Meldung, die so in der Oberfläche stehen darf."""


# ---------- Beiträge verstehen
def lesen(m):
    """Was an einer Nachricht wichtig ist, oder None. Eigene Texte zählen nicht, nur weitergeleitete."""
    art, name, groesse = "", "", 0
    medium = type(getattr(m, "media", None)).__name__
    if medium == "MessageMediaPhoto":
        art = "bild"
    elif medium == "MessageMediaDocument" and m.file:
        name, groesse = sauber(m.file.name or f"Datei{m.file.ext or ''}"), m.file.size or 0
        art = "bild" if ext(name) in IMAGE else "datei" if annehmbar(name) else ""
    elif m.message and m.fwd_from:
        art = "text"
    if not art:
        return None
    q = getattr(m.fwd_from, "from_id", None) if m.fwd_from else None
    return dict(id=m.id, art=art, name=name, groesse=groesse, text=m.message or "", album=m.grouped_id, quelle=str(q) if q else "")


def titel(texte):
    """Die erste Zeile, die nach einem Namen aussieht und nicht nach Werbung."""
    for zeile in "\n".join(texte).splitlines():
        if re.search(r"https?://|t\.me/|www\.|@\w{4,}", zeile):
            continue
        z = re.sub(r"#\w+", " ", zeile)
        z = re.sub(r"[^\w\s\-+&'’().,!/]", " ", z)
        z = re.sub(r"\s+", " ", z).strip(" -.,/")
        if 3 <= len(z) <= 90 and re.search(r"[^\W\d_]{3}", z) and not NICHTSSAGEND.match(z):
            return sauber(z, 100)
    return ""


def gruppen(L):
    """Nachrichten einer Weiterleitung zu Aufträgen ordnen: [(Nachrichten, Name, eigener Ordner?)] und übrige Bilder.

    Üblich ist erst das Bild mit dem Namen, dann die Dateien. Steht das Bild hinten, gilt es andersherum.
    """
    if not L:
        return [], []
    hinten = L[0]["art"] == "datei" and L[-1]["art"] != "datei"
    teile, da = [], []
    for x in L:
        album = da and x["album"] and x["album"] == da[-1]["album"]
        fremd = da and x["quelle"] and da[-1]["quelle"] and x["quelle"] != da[-1]["quelle"]
        voll = any((y["art"] == "datei") != hinten for y in da)
        if da and not album and (fremd or voll and (x["art"] == "datei") == hinten):
            teile.append(da)
            da = []
        da.append(x)
    teile.append(da)
    rest = teile.pop() if not any(x["art"] == "datei" for x in teile[-1]) else []
    out = []
    for g in teile:
        dateien = [x for x in g if x["art"] == "datei"]
        if not dateien:
            continue
        if len(dateien) < len(g):
            out.append((g, titel([x["text"] for x in g if x["art"] != "datei"]) or _stamm(dateien), True))
            continue
        nach, lose = {}, []
        for x in dateien:
            nach.setdefault(x["name"], []).append(x)
        for _, alle, s in archive(sorted(nach)):
            xs = [x for n in alle for x in nach.pop(n)]
            n = titel([x["text"] for x in xs]) if NICHTSSAGEND.match(s) else ""
            out.append((sorted(xs, key=lambda x: x["id"]), n or sauber(anzeigename(s)), bool(n)))
        for xs in nach.values():
            lose += xs
        if lose:
            lose.sort(key=lambda x: x["id"])
            out.append((lose, _stamm(lose), len(lose) > 1))
    return sorted(out, key=lambda a: a[0][0]["id"]), rest


def _stamm(dateien):
    a = archive([x["name"] for x in dateien])
    s = a[0][2] if a else dateien[0]["name"].rsplit(".", 1)[0]
    if not a and len(dateien) > 1:
        s = re.sub(r"[\s_-]*(\d+|[a-z])$", "", s, flags=re.I)
    if NICHTSSAGEND.match(s):
        s = titel([x["text"] for x in dateien]) or s
    return sauber(anzeigename(s) if s else "Neue Dateien")


def gr(b):
    return f"{b / 1e9:.1f} GB".replace(".", ",") if b >= 1e9 else f"{max(1, round(b / 1e6))} MB"


def _meldung(a):
    n, z = a["name"], a["zustand"]
    if z == "fehler":
        return f"⚠️ {n}: nicht geladen. {a['grund']}. In PrintVault kannst du es erneut versuchen."
    if z == "geladen":
        return f"⚠️ {n}: geladen, aber nicht entpackt. {a['grund']}." if a["grund"] else f"📦 {n}: geladen, wird entpackt"
    if z == "fertig":
        return f"✅ {n}: liegt im Eingang"
    if a["grund"]:
        return f"⏳ {n}: unterbrochen. {a['grund']}. Neuer Versuch folgt von selbst."
    if z == "wartet":
        return f"⏳ {n}: in der Warteschlange ({gr(a['von'])})"
    return f"⬇️ {n}: {int(a['da'] / max(a['von'], 1) * 100)} % von {gr(a['von'])}"


def _klartext(e):
    n = type(e).__name__
    if isinstance(e, Fehler):
        return str(e)
    if getattr(e, "seconds", None):
        return f"Telegram verlangt eine Pause von {max(1, round(e.seconds / 60))} Minuten"
    if isinstance(e, OSError) and e.errno == 28:
        return "Der Speicherplatz reicht nicht"
    if isinstance(e, (ConnectionError, asyncio.TimeoutError)):
        return "Telegram ist gerade nicht erreichbar"
    return {
        "PhoneCodeInvalidError": "Der Code stimmt nicht", "PhoneCodeEmptyError": "Der Code fehlt",
        "PhoneCodeExpiredError": "Der Code ist abgelaufen, bitte von vorn beginnen",
        "PhoneNumberInvalidError": "Die Telefonnummer stimmt nicht. Sie beginnt mit +49",
        "PhoneNumberBannedError": "Telegram hat diese Nummer gesperrt",
        "PhoneNumberFloodError": "Zu viele Versuche, bitte morgen noch einmal",
        "ApiIdInvalidError": "api_id oder api_hash stimmt nicht",
        "PasswordHashInvalidError": "Das Passwort stimmt nicht",
        "ChannelPrivateError": "Der Kanal ist nicht mehr da", "ChannelInvalidError": "Der Kanal ist nicht mehr da",
    }.get(n, f"Das hat nicht geklappt ({n})")


ABGEMELDET = {"AuthKeyUnregisteredError", "AuthKeyInvalidError", "AuthKeyDuplicatedError", "AuthKeyPermEmptyError", "SessionRevokedError",
              "SessionExpiredError", "UserDeactivatedError", "UserDeactivatedBanError", "UnauthorizedError"}


def _client(sitzung, api_id, api_hash):
    from telethon import TelegramClient
    logging.getLogger("telethon").setLevel(logging.WARNING)
    return TelegramClient(sitzung, api_id, api_hash, device_model="PrintVault", system_version="Server", app_version="2",
                          lang_code="de", system_lang_code="de", flood_sleep_threshold=120, connection_retries=5, retry_delay=5)


class Telegram:
    def __init__(self, daten, eingang, client=_client):
        self.ordner, self.E, self.neuer_client = os.path.join(daten, "telegram"), eingang, client
        os.makedirs(self.ordner, exist_ok=True)
        os.chmod(self.ordner, 0o700)
        self.zugang = self._laden("zugang.json")
        self.stand_ = {"gesehen": 0, "nr": 0, "auftraege": [], **self._laden("stand.json")}
        self.c, self.telefon, self.probe = None, "", {}
        self.schritt, self.hinweis, self.offline = ("an" if self.zugang else "aus"), "", False
        self.sperre = asyncio.Lock()
        self.wach, self.arbeit = asyncio.Event(), asyncio.Event()
        self.tasks, self.neueste, self.seit, self.geschrieben = [], 0, 0, 0

    # ---------- Ablage
    def _laden(self, n):
        try:
            with open(os.path.join(self.ordner, n), encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except ValueError:
            log.warning("telegram/%s ist beschädigt und wird neu angelegt", n)
            return {}

    def _sichern(self, n, d):
        p = os.path.join(self.ordner, n)
        with open(os.open(p + ".neu", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(p + ".neu", p)

    def merken(self):
        A = self.stand_["auftraege"]
        alt = [a for a in A if a["zustand"] in ("fertig", "fehler")][:-60]
        if alt:
            self.stand_["auftraege"] = [a for a in A if a not in alt]
        self._sichern("stand.json", self.stand_)

    @property
    def sitzung(self):
        return os.path.join(self.ordner, "sitzung")

    def _sitzung_weg(self):
        for x in os.listdir(self.ordner):
            if x.startswith("sitzung"):
                os.unlink(os.path.join(self.ordner, x))

    # ---------- Oberfläche
    def stand(self):
        jetzt = time.time()
        A = [a for a in self.stand_["auftraege"] if a["zustand"] != "fertig" or jetzt - a["zeit"] < 86400]
        k, w = self.stand_.get("kanal"), self.stand_.get("willkommen")
        return dict(an=self.E.an, schritt=self.schritt, hinweis=self.hinweis, offline=self.offline,
                    link=f"https://t.me/c/{k[0]}/{w}" if k and w and self.schritt == "an" else "",
                    auftraege=[{x: a[x] for x in ("nr", "name", "zustand", "grund", "da", "von")} for a in A[-20:]][::-1])

    async def tun(self, was, d):
        """Eine Aktion aus der Oberfläche. Fehler kommen als Klartext, Eingaben landen nie im Protokoll."""
        f = {"code": self.code_anfordern, "anmelden": self.code_pruefen, "passwort": self.passwort_pruefen, "abbrechen": self.abbrechen,
             "trennen": self.trennen, "kanal": self.kanal_neu, "nochmal": self.nochmal, "weg": self.weg}.get(was)
        if not f:
            raise Fehler("Unbekannte Aktion")
        async with self.sperre:
            try:
                await f(d)
            except Fehler:
                raise
            except Exception as e:
                log.info("Telegram, %s: %s", was, type(e).__name__)
                if type(e).__name__ == "PhoneCodeExpiredError":
                    await self._ab()
                raise Fehler(_klartext(e)) from None
        return self.stand()

    async def code_anfordern(self, d):
        if self.schritt == "an":
            raise Fehler("Telegram ist schon verbunden")
        api_id, api_hash = str(d.get("api_id", "")).strip(), str(d.get("api_hash", "")).strip().lower()
        tel = re.sub(r"[\s()/-]", "", str(d.get("telefon", "")))
        tel = re.sub(r"^00", "+", tel)
        if re.fullmatch(r"0\d+", tel):
            tel = "+49" + tel[1:]
        if not re.fullmatch(r"\d{4,12}", api_id):
            raise Fehler("Die api_id besteht nur aus Ziffern")
        if not re.fullmatch(r"[0-9a-f]{32}", api_hash):
            raise Fehler("Der api_hash hat 32 Zeichen, bitte vollständig kopieren")
        if not re.fullmatch(r"\+\d{7,15}", tel):
            raise Fehler("Die Telefonnummer stimmt nicht. Sie beginnt mit +49")
        await self._ab()
        self.c = self.neuer_client(self.sitzung, int(api_id), api_hash)
        try:
            await self.c.connect()
            r = await self.c.send_code_request(tel)
        except BaseException:
            await self._ab()
            raise
        self.telefon, self.probe = tel, {"api_id": int(api_id), "api_hash": api_hash}
        per = type(getattr(r, "type", None)).__name__
        self.schritt = "code"
        self.hinweis = ("Der Code kommt als Nachricht von „Telegram“ in deiner Telegram-App." if per == "SentCodeTypeApp" else
                        "Der Code kommt per SMS." if "Sms" in per else "Telegram schickt dir jetzt einen Code.")

    async def code_pruefen(self, d):
        if self.schritt != "code":
            raise Fehler("Bitte von vorn beginnen")
        try:
            await self.c.sign_in(self.telefon, re.sub(r"\D", "", str(d.get("code", ""))))
        except Exception as e:
            if type(e).__name__ != "SessionPasswordNeededError":
                raise
            self.schritt, self.hinweis = "passwort", "Dein Konto hat zusätzlich ein Passwort (Bestätigung in zwei Schritten)."
            return
        await self._drin()

    async def passwort_pruefen(self, d):
        if self.schritt != "passwort":
            raise Fehler("Bitte von vorn beginnen")
        await self.c.sign_in(password=str(d.get("passwort", "")))
        await self._drin()

    async def _drin(self):
        self._sichern("zugang.json", self.probe)
        self.zugang, self.probe, self.telefon = self.probe, {}, ""
        for x in os.listdir(self.ordner):
            os.chmod(os.path.join(self.ordner, x), 0o600)
        self.schritt, self.hinweis = "an", ""
        log.info("Telegram ist verbunden")
        self._los()

    async def abbrechen(self, d):
        if self.schritt in ("code", "passwort"):
            await self._ab()

    async def _ab(self):
        """Eine halbe oder beendete Anmeldung wegräumen."""
        c, self.c = self.c, None
        if c:
            try:
                await c.disconnect()
            except Exception:
                pass
        self._sitzung_weg()
        self.schritt, self.hinweis, self.telefon, self.probe = "aus", "", "", {}

    async def trennen(self, d):
        await self._halt()
        try:
            if self.c:
                if not self.c.is_connected():
                    await asyncio.wait_for(self.c.connect(), 20)
                await asyncio.wait_for(self.c.log_out(), 20)
            weg = True
        except Exception as e:
            log.info("Telegram, abmelden: %s", type(e).__name__)
            weg = False
        self._zugang_weg()
        await self._ab()
        if not weg:
            self.hinweis = "Getrennt. Telegram war nicht erreichbar: Beende die Sitzung „PrintVault“ bitte in Telegram unter Einstellungen, Geräte."

    def _zugang_weg(self):
        self.zugang = {}
        if os.path.exists(p := os.path.join(self.ordner, "zugang.json")):
            os.unlink(p)

    async def kanal_neu(self, d):
        if self.schritt != "an":
            raise Fehler("Telegram ist nicht verbunden")
        self.stand_.pop("kanal", None)
        self.hinweis = ""
        self.wach.set()

    async def nochmal(self, d):
        for a in self.stand_["auftraege"]:
            if a["nr"] == d.get("nr") and a["zustand"] in ("fehler", "wartet"):
                a.update(zustand="wartet", grund="", versuche=0, faellig=0)
        self.merken()
        self.arbeit.set()

    async def weg(self, d):
        """Einen gescheiterten Download aus der Liste nehmen. Der Beitrag im Kanal bleibt."""
        self.stand_["auftraege"] = [a for a in self.stand_["auftraege"] if a["nr"] != d.get("nr") or a["zustand"] != "fehler"]
        self.merken()

    # ---------- Laufen
    def start(self):
        if self.zugang and self.E.an:
            self._los()

    def _los(self):
        if not self.E.an:
            return
        self.tasks = [asyncio.create_task(self._sammeln()), asyncio.create_task(self._arbeiten())]
        self.arbeit.set()

    async def _halt(self):
        for t in self.tasks:
            t.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)
        self.tasks = []

    async def ende(self):
        await self._halt()
        if self.c:
            try:
                await self.c.disconnect()
            except Exception:
                pass

    async def _verbunden(self):
        if not self.c:
            self.c = self.neuer_client(self.sitzung, self.zugang["api_id"], self.zugang["api_hash"])
        if not self.c.is_connected():
            await self.c.connect()
        if not await self.c.is_user_authorized():
            raise Abgemeldet
        self.offline = False

    async def _kanal(self):
        from telethon import events, functions
        from telethon.tl.types import InputPeerChannel
        if not self.stand_.get("kanal"):
            fund = None
            async for g in self.c.iter_dialogs():
                e = g.entity
                if getattr(e, "broadcast", False) and getattr(e, "creator", False) and not getattr(e, "username", None) and (e.title or "").strip().lower() == KANAL.lower():
                    fund = e
                    break
            if not fund:
                r = await self.c(functions.channels.CreateChannelRequest(title=KANAL, about="Weitergeleitetes landet im Eingang von PrintVault.", megagroup=False))
                fund = r.chats[0]
            # Ein anderer Kanal zählt seine Nachrichten neu
            if self.stand_.get("zuletzt_kanal") != fund.id:
                self.stand_["gesehen"] = 0
                for a in self.stand_["auftraege"]:
                    a["meldung"] = 0
                    if a["zustand"] in OFFEN:
                        a.update(zustand="fehler", grund="Der alte Kanal ist nicht mehr da, bitte neu weiterleiten")
            self.stand_.update(kanal=[fund.id, fund.access_hash], zuletzt_kanal=fund.id)
            self.merken()
            w = await self.c.send_message(InputPeerChannel(fund.id, fund.access_hash), WILLKOMMEN, silent=True)
            self.stand_["willkommen"] = w.id
            self.merken()
        k = InputPeerChannel(*self.stand_["kanal"])
        if getattr(self.c, "_pv_kanal", None) != k.channel_id:
            async def neu(_):
                self.wach.set()
            self.c.add_event_handler(neu, events.NewMessage(chats=k))
            self.c._pv_kanal = k.channel_id
        return k

    async def _sammeln(self):
        """Neue Beiträge finden und Aufträge anlegen."""
        pause = 5
        while True:
            warte = 60
            try:
                await self._verbunden()
                k = await self._kanal()
                warte = min(await self._neues(k), await self._nachsehen(k))
                self.hinweis, pause = "", 5
            except asyncio.CancelledError:
                raise
            except Exception as e:
                n = type(e).__name__
                if isinstance(e, Abgemeldet) or n in ABGEMELDET:
                    log.warning("Telegram hat die Anmeldung beendet")
                    self.tasks[1].cancel()
                    await asyncio.gather(self.tasks[1], return_exceptions=True)
                    self._zugang_weg()
                    await self._ab()
                    self.hinweis = "Telegram hat die Anmeldung beendet. Bitte neu verbinden."
                    return
                if n in ("ChannelPrivateError", "ChannelInvalidError"):
                    self.hinweis = "Der Kanal „PrintVault“ ist in Telegram nicht mehr da."
                    warte = 3600
                else:
                    log.info("Telegram: %s", n)
                    self.offline = isinstance(e, (ConnectionError, OSError, asyncio.TimeoutError))
                    warte = pause = min(max(pause * 2, getattr(e, "seconds", 0) or 0), 3600)
            self.wach.clear()
            try:
                await asyncio.wait_for(self.wach.wait(), warte)
            except asyncio.TimeoutError:
                pass

    async def _neues(self, k):
        """Gibt zurück, wann es weitergehen soll."""
        roh = [m async for m in self.c.iter_messages(k, min_id=self.stand_["gesehen"], reverse=True)]
        L = [x for x in map(lesen, roh) if x]
        jetzt = time.monotonic()
        if not L:
            if roh:
                self.stand_["gesehen"] = roh[-1].id
                self.merken()
            return 60
        if L[-1]["id"] != self.neueste:
            self.neueste, self.seit = L[-1]["id"], jetzt
        if jetzt - self.seit < RUHE:
            return RUHE / 3
        fertig, rest = gruppen(L)
        if rest and jetzt - self.seit >= BILD_WARTET:
            rest = []
        for xs, name, eigen in fertig:
            self.stand_["nr"] += 1
            self.stand_["auftraege"].append(dict(
                nr=self.stand_["nr"], name=name, eigen=eigen, zustand="wartet", grund="", versuche=0, faellig=0, zeit=time.time(), meldung=0,
                da=0, von=sum(x["groesse"] for x in xs), ziel="", archive=[], teile=[[x["id"], x["art"], x["name"], x["groesse"]] for x in xs if x["art"] != "text"]))
            log.info("Telegram: neuer Auftrag „%s“, %s", name, gr(self.stand_["auftraege"][-1]["von"]))
        self.stand_["gesehen"] = rest[0]["id"] - 1 if rest else roh[-1].id
        self.merken()
        for a in self.stand_["auftraege"][-len(fertig):] if fertig else ():
            await self._melden(a, k)
        self.arbeit.set()
        return 60

    async def _nachsehen(self, k):
        """Hat der Eingang Geladenes entpackt?"""
        warte = 60
        for a in self.stand_["auftraege"]:
            if a["zustand"] != "geladen":
                continue
            grund = next((f[1] for r, f in dict(self.E.fehler).items() if r in a["archive"]), "")
            if not any(os.path.exists(os.path.join(self.E.pfad, r)) for r in a["archive"]):
                a.update(zustand="fertig", grund="", zeit=time.time())
            elif grund != a["grund"]:
                a["grund"] = grund
            else:
                if not a["grund"]:
                    warte = 10
                continue
            self.merken()
            await self._melden(a, k)
        return warte

    async def _melden(self, a, k):
        """Den Stand unter den Beitrag schreiben. Klappt das nicht, stört es nicht weiter."""
        t = _meldung(a)
        try:
            if a["meldung"]:
                await self.c.edit_message(k, a["meldung"], t)
            else:
                a["meldung"] = (await self.c.send_message(k, t, reply_to=a["teile"][0][0], silent=True)).id
                self.merken()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            if type(e).__name__ != "MessageNotModifiedError":
                log.info("Telegram, Rückmeldung: %s", type(e).__name__)

    async def _arbeiten(self):
        while True:
            jetzt = time.time()
            offen = [a for a in self.stand_["auftraege"] if a["zustand"] in OFFEN]
            a = next((a for a in offen if a["faellig"] <= jetzt), None)
            if not a or not self.stand_.get("kanal") or not self.c or not self.c.is_connected():
                self.arbeit.clear()
                try:
                    await asyncio.wait_for(self.arbeit.wait(), 10 if offen else 3600)
                except asyncio.TimeoutError:
                    pass
                continue
            k = await self._kanal_kurz()
            try:
                await self._holen(a, k)
                a.update(grund="", versuche=0)
            except asyncio.CancelledError:
                self.merken()
                raise
            except Verschwunden:
                await asyncio.to_thread(shutil.rmtree, self._zwischen(a), True)
                self.stand_["auftraege"].remove(a)
                self.merken()
                continue
            except Exception as e:
                s = getattr(e, "seconds", 0) or 0
                a["versuche"] += 0 if s else 1
                a.update(zustand="fehler" if a["versuche"] >= VERSUCHE else a["zustand"] if a["zustand"] == "ablegen" else "wartet", grund=_klartext(e),
                         faellig=time.time() + (s or PAUSEN[min(a["versuche"], len(PAUSEN)) - 1]), zeit=time.time())
                log.info("Telegram: „%s“ unterbrochen: %s", a["name"], type(e).__name__)
            self.merken()
            await self._melden(a, k)

    async def _kanal_kurz(self):
        from telethon.tl.types import InputPeerChannel
        return InputPeerChannel(*self.stand_["kanal"])

    # ---------- Laden
    def _zwischen(self, a):
        return os.path.join(self.E.pfad, f".telegram-{a['nr']}")

    async def _holen(self, a, k):
        d = self._zwischen(a)
        if a["zustand"] == "ablegen" and not os.path.isdir(d):
            return self._abgelegt(a)  # direkt nach dem Verschieben neu gestartet
        N = {m.id: m for m in await self.c.get_messages(k, ids=[t[0] for t in a["teile"]]) if m}
        if not N:
            raise Verschwunden  # Beitrag im Kanal gelöscht: der Auftrag ist abgesagt
        if any(t[0] not in N for t in a["teile"] if t[1] == "datei"):
            raise Fehler("Ein Teil des Beitrags wurde im Kanal gelöscht")
        fertig = sum(os.path.getsize(os.path.join(d, x)) for x in os.listdir(d)) if os.path.isdir(d) else 0
        if shutil.disk_usage(self.E.pfad).free < 2 * a["von"] - fertig + RESERVE:  # Platz auch fürs Entpacken
            raise Fehler("Der Speicherplatz reicht nicht")
        os.makedirs(d, exist_ok=True)
        a.update(zustand="laedt", grund="", da=0)
        self.merken()
        await self._melden(a, k)
        self.geschrieben = time.monotonic()
        namen, bilder = set(), 0
        for i, art, name, groesse in a["teile"]:
            if i not in N:
                continue
            if art == "bild":
                bilder += 1
                name = name or f"Bild {bilder}.jpg"
            s, p, e = name.rpartition(".")
            n = 2
            while name.lower() in namen:
                name, n = f"{s} ({n}){p}{e}", n + 1
            namen.add(name.lower())
            ziel = os.path.join(d, name)
            if art == "bild":
                if not os.path.exists(ziel):
                    b = await self.c.download_media(N[i], file=bytes)
                    if b:
                        await asyncio.to_thread(_schreiben, ziel, b)
            else:
                await self._datei(a, k, N[i], ziel, groesse)
        a["zustand"] = "ablegen"
        self.merken()
        await asyncio.to_thread(self._ablegen, a, d)
        self._abgelegt(a)

    async def _datei(self, a, k, m, ziel, groesse):
        vorher = a["da"]
        if os.path.exists(ziel) and os.path.getsize(ziel) == groesse:
            a["da"] += groesse
            return
        teil = ziel + ".teil"
        ab = os.path.getsize(teil) // STUECK * STUECK if os.path.exists(teil) else 0
        f, strom = await asyncio.to_thread(open, teil, "r+b" if ab else "wb"), None
        try:
            f.seek(ab)
            f.truncate()
            a["da"] = vorher + ab
            if ab < groesse:
                strom = self.c.iter_download(m.media, offset=ab, request_size=STUECK)
                async for b in strom:
                    await asyncio.to_thread(f.write, b)
                    ab += len(b)
                    a["da"] = vorher + ab
                    if time.monotonic() - self.geschrieben > 30:
                        self.geschrieben = time.monotonic()
                        await self._melden(a, k)
                    if ab >= groesse:
                        break
        finally:
            await asyncio.to_thread(f.close)
            with contextlib.suppress(Exception):  # nach einem Abbruch die Verbindung zurückgeben
                await strom.close()
        if ab != groesse:
            if ab > groesse:
                os.unlink(teil)
            raise Fehler("Die Datei kam nicht vollständig an")
        os.rename(teil, ziel)

    def _ablegen(self, a, d):
        _freigeben(d)
        wurzel, namen = self.E.pfad, sorted(os.listdir(d))
        stamm = {m["s"].lower() for n in namen if (m := BAND.match(n))}
        zu = self._gehoert_zu(a, stamm) if stamm else None
        if zu is None and not a["eigen"] and not (stamm and any(os.path.lexists(os.path.join(wurzel, n)) for n in namen)):
            zu = wurzel
        if zu is None:
            ziel = frei(os.path.join(wurzel, sauber(a["name"])))
            a.update(ziel=os.path.relpath(ziel, wurzel), archive=[])
            os.rename(d, ziel)
            orte = [os.path.join(ziel, n) for n in namen]
        else:
            orte = []
            for n in namen:
                p = frei(os.path.join(zu, n))
                os.rename(os.path.join(d, n), p)
                orte.append(p)
            os.rmdir(d)
        orte = [os.path.relpath(p, wurzel) for p in orte]
        a["archive"] = [p for p in orte if BAND.match(os.path.basename(p)) or ext(p) in ("zip", "rar", "7z")]

    def _gehoert_zu(self, a, stamm):
        """Nachgereichter Teil eines Archivs: in den Ordner, in dem die anderen Teile schon liegen."""
        for b in reversed(self.stand_["auftraege"]):
            if b is a or b["zustand"] != "geladen":
                continue
            for r in b["archive"]:
                m = BAND.match(os.path.basename(r))
                if m and m["s"].lower() in stamm and os.path.exists(p := os.path.join(self.E.pfad, r)):
                    return os.path.dirname(p)
        return None

    def _abgelegt(self, a):
        a.update(zustand="geladen" if a["archive"] else "fertig", da=a["von"], zeit=time.time())
        log.info("Telegram: „%s“ geladen", a["name"])
        self.E.los.set()
        self.wach.set()


class Abgemeldet(Exception):
    pass


class Verschwunden(Exception):
    pass


def _schreiben(p, b):
    with open(p + ".teil", "wb") as f:
        f.write(b)
    os.rename(p + ".teil", p)
