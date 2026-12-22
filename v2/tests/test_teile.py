import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
from scan import anzeigename, modelle  # noqa: E402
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


def test_bild_aus_ctb(tmp_path):
    import struct

    from render import bild_aus_druckdatei
    rot = 31 << 11
    d = struct.pack("<21I", 0x12FD0107, 48, 48, *[0] * 18).ljust(96, b"\0") + struct.pack("<4I", 4, 2, 112, 6) + struct.pack("<3H", rot | 32, 6, 31)
    p = tmp_path / "a.ctb"
    p.write_bytes(d)
    b = bild_aus_druckdatei(str(p))
    assert b.size == (4, 2) and b.getpixel((2, 1)) == (248, 0, 0, 255) and b.getpixel((3, 1)) == (0, 0, 248, 255)
