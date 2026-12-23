import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from scan import anzeigename, modelle, sammelpaket  # noqa: E402
from teile import stuetzen, teile  # noqa: E402


def T(namen, modell=""):
    return teile([(i, n, 100) for i, n in enumerate(namen)], modell)


def test_stuetzen():
    assert stuetzen("Presupported/STL_A_Head_Supported.stl") == 1
    assert stuetzen("Unsupported/Head.stl") == 0
    assert stuetzen("no supports/Head.stl") == 0
    assert stuetzen("Kopf.stl") is None
    assert stuetzen("Support Soldier.stl") == 1  # bekannte Grenze: „Support“ als Name


def test_figuren_und_stuetzen_werden_ein_teil():
    n = [f"{o}{f}_{t}{e}.stl" for o, e in (("Unsupported/Lad_", ""), ("Presupported/STL_Lad_", "_Supported"))
         for f in "AB" for t in ("Head01", "Head02", "Torso01", "Legs")]
    L = T(n)
    assert len(L) == 8
    assert {p["fig"] for p in L} == {"Figur A", "Figur B"}
    assert [p["n"] for p in L if p["fig"] == "Figur A"] == ["Kopf 1", "Kopf 2", "Körper 1", "Beine"]
    assert all({v[2] for v in p["v"]} == {0, 1} for p in L)


def test_nummern_zaehlen_richtig():
    L = T([f"body_{i}.stl" for i in range(1, 12)] + ["hand_1.stl", "hand_2.stl"])
    assert [p["n"] for p in L if p["g"] == "Körper"] == [f"Körper {i}" for i in range(1, 12)]
    assert sum(p["g"] == "Hände und Arme" for p in L) == 2


def test_formate_zusammen():
    L = T(["STL/clip.stl", "STEP/clip.step", "clip.3mf"])
    assert len(L) == 1 and L[0]["v"][0][1] == "STL"


def test_modelle():
    f = ["Miniaturen/Orks/Boss/Supported/a.stl", "Miniaturen/Orks/Boss/bild.jpg", "Deko und Spielzeug/Vase/v.stl",
         "00_Eingang/neu.stl", "_Prüfen/X/x.stl", "Funktional/Neue Art/A/a.3mf", "Funktional/Neue Art/B/b.3mf", "_Duplikate/x/y.stl"]
    M = {m["path"]: m for m in modelle([(i, n, 10) for i, n in enumerate(f)])}
    assert set(M) == {"Miniaturen/Orks/Boss", "Deko und Spielzeug/Vase", "00_Eingang/neu.stl", "_Prüfen/X", "Funktional/Neue Art/A", "Funktional/Neue Art/B"}
    assert M["Miniaturen/Orks/Boss"]["cover"] == [1] and M["Miniaturen/Orks/Boss"]["d"] == "SLA"
    assert M["00_Eingang/neu.stl"]["c"] == "?" and M["Funktional/Neue Art/A"]["g"] == "Neue Art"


def test_name():
    assert anzeigename("RifleLadsB (MrModulork 2025-11)") == "RifleLadsB"


def test_werbung_im_namen():
    for a, b in {"Kill_Squad_Syndicate_t_me_KANAL_aka": "Kill Squad Syndicate", "t.me_kanal_Ork_Boss": "Ork Boss", "Ork Boss (@kanalname)": "Ork Boss",
                 "Elf [t.me/kanal]": "Elf", "@kanal_only": "@kanal only", "Get_me_out": "Get me out", "Cat_me_ow": "Cat me ow", "Ork-Boss": "Ork-Boss"}.items():
        assert anzeigename(a) == b


def test_sammelpaket():
    for n in ("Studio October 2026", "Studio_Oct_2026", "March release", "Studio 2025-11", "Patreon 11.2025"):
        assert sammelpaket(n), n
    for n in ("Marching Orks", "March of the Dead", "May Queen", "Ork Boss 75mm", "Mars 2020"):
        assert not sammelpaket(n), n


def test_pakete_aufteilen():
    def M(*f):
        return {m["path"][11:] for m in modelle([(i, "00_Eingang/" + n, 10) for i, n in enumerate(f)])}
    o = "Studio October 2026"
    # Bild aus Telegram und Verpackung stören nicht, Bilder neben den Sets werden kein Modell
    assert M(f"{o}/Bild 1.jpg", f"{o}/paket/Boss/Supported/a.stl", f"{o}/paket/Boss/b.jpg", f"{o}/paket/Elf/e.stl", f"{o}/paket/Renders/r.jpg") == {f"{o}/paket/Boss", f"{o}/paket/Elf"}
    # Zwischenordner mit fertigen Sets
    assert M(f"{o}/Fahrzeuge/Panzer/STL/a.stl", f"{o}/Fahrzeuge/Buggy/STL/a.stl", f"{o}/Boss/STL/a.stl") == {f"{o}/Fahrzeuge/Panzer", f"{o}/Fahrzeuge/Buggy", f"{o}/Boss"}
    # Der Monat steht erst im Archivnamen
    assert M("Beitrag/Bild 1.jpg", f"Beitrag/{o}/A1/a.stl", f"Beitrag/{o}/B1/a.stl") == {f"Beitrag/{o}/A1", f"Beitrag/{o}/B1"}
    # Bleibt zusammen: Struktur, Körperteile, lose Dateien, gewöhnliches Set
    for f in ([f"{o}/Supported/Boss/a.stl", f"{o}/Unsupported/Boss/a.stl"], [f"{o}/Heads/a.stl", f"{o}/Bodies/b.stl"], [f"{o}/a.stl", f"{o}/X/b.stl"]):
        assert M(*f) == {o}
    assert M("Kill Squad/Bild 1.jpg", "Kill Squad/Mann A/STL/a.stl", "Kill Squad/Mann B/STL/a.stl") == {"Kill Squad"}


def test_paket_gibt_einordnung_weiter(tmp_path, monkeypatch):
    import main
    o = tmp_path / "f/00_Eingang/Studio October 2026"
    o.mkdir(parents=True)
    (o / "a.stl").write_bytes(b"1")
    for k, v in {"FILES": "f", "DATA": "d", "THUMBS": "d/v", "EIGENE": "d/e"}.items():
        monkeypatch.setattr(main, k, str(tmp_path / v))
    L = main.Lager()
    L.einlesen()
    (m,) = L.modelle.values()
    L.setzen(m["i"], {"c": "Miniaturen", "g": "Sonstiges"})
    for n in ("Boss", "Elf"):
        (o / n / "STL").mkdir(parents=True)
        (o / n / "STL" / f"{n}.stl").write_bytes(n.encode())
    (o / "a.stl").unlink()
    L.einlesen()
    alle = {j["n"]: j for j in map(L.modell_json, L.modelle.values())}
    assert set(alle) == {"Boss", "Elf"} and all(j["c"] == "Miniaturen" and j["a"] for j in alle.values())
    # Rückgängig bleibt rückgängig
    L.setzen(alle["Boss"]["i"], {"c": None, "g": None})
    L.einlesen()
    assert L.modell_json(L.modelle[alle["Boss"]["i"]])["c"] == "?"


def test_bild_aus_ctb(tmp_path):
    import struct

    from render import bild_aus_druckdatei
    rot = 31 << 11
    d = struct.pack("<21I", 0x12FD0107, 48, 48, *[0] * 18).ljust(96, b"\0") + struct.pack("<4I", 4, 2, 112, 6) + struct.pack("<3H", rot | 32, 6, 31)
    p = tmp_path / "a.ctb"
    p.write_bytes(d)
    b = bild_aus_druckdatei(str(p))
    assert b.size == (4, 2) and b.getpixel((2, 1)) == (248, 0, 0, 255) and b.getpixel((3, 1)) == (0, 0, 248, 255)
