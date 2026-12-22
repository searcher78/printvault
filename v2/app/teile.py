"""Aus den Dateien eines Modellordners werden Teile.

Ein Teil ist ein Eintrag, egal ob es als STL, STEP und 3MF oder mit und ohne
Stützen vorliegt. Gruppen entstehen nur aus Ordner- und Dateinamen.
"""
import re
from collections import Counter, defaultdict

MESH = {"stl", "obj", "3mf", "step", "stp"}
SLICER = {"lys": "Lychee", "lyt": "Lychee", "chitubox": "Chitubox", "ctb": "Chitubox", "goo": "Chitubox"}
CAD = {"pdo", "f3d", "scad", "blend", "fcstd"}
IMAGE = {"jpg", "jpeg", "png", "webp", "avif", "gif"}
RANK = {"stl": 0, "obj": 1, "3mf": 2, "step": 3, "stp": 3}

UNSUP = re.compile(r"un-?supported|unsupp?\b|no[\W_]*supports?|without[\W_]*supports?|ohne[\W_]*stützen|supportless|support[\W_]*free", re.I)
SUP = re.compile(r"(?:pre[\W_]*)?supported|(?:with[\W_]*)?supports?(?![a-z])|(?<![a-z])supp?(?![a-z])|mit[\W_]*stützen", re.I)
STRUKTUR = re.compile(r"^(?:stl|stls|obj|3mf|step|steps|files?|dateien|models?|modelle?|lychee|lys|chitubox|ctb|print|parts?|teile|(?:filament|resin|fdm|sla)(?:[\W_].*)?)$", re.I)

# (Gruppe, Wort im Singular, Muster). Die Reihenfolge entscheidet bei Mehrdeutigkeit.
WORTE = [
    ("Köpfe", "Kopf", r"heads?|helmets?|helms?|faces?|skulls?|kopf|köpfe"),
    ("Waffen", "Waffe", r"rifles?|guns?|weapons?|pistols?|swords?|axes?|blades?|cannons?|knife|knives|flamers?|hammers?|sabers?|blasters?|launchers?|bolters?|choppas?|shootas?|waffen?"),
    ("Hände und Arme", "Hand", r"hands?|handgrip|fists?|arms?|shoulders?|pauldrons?|forearms?|hände"),
    ("Körper", "Körper", r"body|bodies|torsos?|chests?|körper|rumpf"),
    ("Beine", "Beine", r"legs?|foot|feet|boots?|thighs?|beine?"),
    ("Bases", "Base", r"bases?(?:\d+mm)?|roundbase"),
    ("Rucksäcke und Zubehör", "Zubehör", r"backpacks?|packs?|bags?|capes?|cloaks?|wings?|tails?|grenades?|pouch(?:es)?|shields?|banners?|jetpacks?"),
]
WORTE = [(g, w, re.compile(rf"(?:{p})\d*", re.I)) for g, w, p in WORTE]


def ext(name):
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def nat(s):
    """Sortierschlüssel, bei dem 10 nach 9 kommt."""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x.lower()) for x in re.split(r"(\d+)", s) if x]


def tokens(s):
    s = re.sub(r"(?<=[a-zäöü])(?=[A-ZÄÖÜ])", " ", s)
    return [t for t in re.split(r"[\s_\-.,()\[\]+]+", s) if t]


def stuetzen(rel):
    """1 = mit, 0 = ohne, None = keine Angabe."""
    if UNSUP.search(rel):
        return 0
    return 1 if SUP.search(rel) else None


def _saubern(s):
    s = SUP.sub(" ", UNSUP.sub(" ", s))
    s = re.sub(r"%20|\+", " ", s)
    return re.sub(r"[\s_]+", " ", s).strip(" -_.")


def _eng(s):
    return re.sub(r"[\W_]+", "", _saubern(s)).lower()


def _ordner(rel, modell):
    """Unterordner ohne reine Struktur wie „STL“ oder „Supported“."""
    out = []
    for d in rel.split("/")[:-1]:
        d = _saubern(d)
        if d and not STRUKTUR.match(d) and _eng(d) != modell:
            out.append(d)
    return out


def anfang(s):
    return next((t for t in re.split(r"[\s_\-.,()\[\]+]+", s) if t), "")


def wort(name):
    for t in tokens(name):
        for g, w, p in WORTE:
            if p.fullmatch(t):
                return g, w
    return None


def teile(files, modell=""):
    """files: [(id, relativer Pfad im Modell, Größe)] -> Liste von Teilen."""
    roh, extra, modell = {}, [], _eng(modell)
    for fid, rel, size in files:
        e, base = ext(rel), rel.split("/")[-1]
        if e in SLICER or e in CAD:
            extra.append(dict(id=fid, n=base, g="Slicer-Dateien" if e in SLICER else "Konstruktionsdateien", fig="", v=[[fid, e.upper(), None, size]]))
            continue
        if e not in MESH:
            continue
        stamm = base[: -len(e) - 1]
        gcode = stamm.lower().endswith(".gcode")
        stamm = re.sub(r"^stl[_ -]+", "", _saubern(stamm), flags=re.I) or stamm
        od = _ordner(rel, modell)
        key = ("/".join(od).lower(), re.sub(r"[\s_\-]+", " ", stamm).lower(), gcode)
        t = roh.setdefault(key, dict(n=stamm, od=od, v=[]))
        t["v"].append([fid, e.upper(), stuetzen(rel), size])

    L = list(roh.values())
    # gleiche Namen in verschiedenen Formatordnern sind schon zusammen; jetzt gemeinsame Anfänge kürzen
    nach_od = defaultdict(list)
    for t in L:
        nach_od["/".join(t["od"])].append(t)
    for grp in nach_od.values():
        toks = [re.split(r"([\s_]+|(?<=\D)-(?=\D))", t["n"]) for t in grp]
        k = 0
        if len(grp) > 2:
            while all(len(x) > k + 2 for x in toks) and len({x[k].lower() for x in toks}) == 1:
                k += 2
        for t, x in zip(grp, toks):
            t["kurz"] = "".join(x[k:]).replace("_", " ").strip() or t["n"]

    # Figuren: erst Unterordner, sonst ein einzelner Buchstabe am Anfang („A Head01“)
    ods = {t["od"][0] if t["od"] else "" for t in L}
    if len(ods) > 1 and len(ods) <= max(2, len(L) * 0.6):
        for t in L:
            t["fig"] = t["od"][0] if t["od"] else "Ohne Unterordner"
    else:
        m = [re.match(r"([A-Z])[\s_]+(?=\S)", t["kurz"]) for t in L]
        c = Counter(x[1] for x in m if x)
        if len(L) >= 6 and all(m) and len(c) > 1 and min(c.values()) > 1:
            for t, x in zip(L, m):
                t["fig"], t["kurz"] = "Figur " + x[1], t["kurz"][x.end():]

    treffer = [wort(t["kurz"]) for t in L]
    koerper = len(L) >= 6 and sum(x is not None for x in treffer) >= 0.4 * len(L)
    anf = Counter()
    if not koerper:
        anf = Counter(anfang(t["kurz"]).lower() for t in L)
    out, schoen = [], {}
    for t, tr in zip(L, treffer):
        name, g = t["kurz"], ""
        if koerper:
            g = tr[0] if tr else "Weitere Teile"
            if tr:
                m = re.fullmatch(r"([^\W\d_]+)[\s_\-]*0*(\d*)", name)
                if m:
                    name = (tr[1] + " " + m[2]).strip() if m[2] or tr[1] != "Hand" else name
        else:
            a = anfang(name)
            if len(L) >= 8 and len(a) > 2 and not a.isdigit() and 2 <= anf[a.lower()] < len(L):
                g = schoen.setdefault(a.lower(), a[0].upper() + a[1:])
            elif len(L) >= 8 and len([1 for c in anf.values() if c > 1]) > 1:
                g = "Weitere Teile"
        v = sorted(t["v"], key=lambda x: (RANK.get(x[1].lower(), 9), x[2] or 0))
        out.append(dict(id=v[0][0], n=name[:1].upper() + name[1:], g=g, fig=t.get("fig", ""), v=v))
    rang = {g: i for i, (g, _, _) in enumerate([WORTE[0], WORTE[3], WORTE[1], WORTE[2], WORTE[4], WORTE[6], WORTE[5]])}
    letzte = {"Weitere Teile": 1, "Slicer-Dateien": 2, "Konstruktionsdateien": 3}
    out += extra
    out.sort(key=lambda t: (letzte.get(t["g"], 0), rang.get(t["g"], 50), nat(t["g"]), nat(t["fig"]), nat(t["n"])))
    return out
