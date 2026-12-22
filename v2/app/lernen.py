"""Vorschläge für neue Modelle, gelernt aus dem, was schon einsortiert ist.

Ein kleines lineares Modell über Wörter aus Ordner- und Dateinamen. Keine KI, kein
Netz: Es rechnet in unter einer Sekunde und lernt mit jeder Korrektur dazu.
"""
import math
import re
from collections import Counter

import numpy as np

from teile import IMAGE, SUP, UNSUP, ext, tokens

EGAL = set("""stl stls obj step stp lys lychee chitubox ctb file files model models modell modelle teil teile part parts the and for with von der die das und mit
ohne für fuer supported unsupported presupported pre support supports free version final new neu copy kopie fixed repaired print printable druck left right links
rechts top bottom front back oben unten vorne hinten body head heads arm arms hand hands leg legs base bases torso full cut split small large image images render
renders readme license txt pdf jpg png complete assembled one all set pack mm cm part1 step1 files1""".split())
LAM = .5
# Allgemeinwissen als Startpunkt, damit auch seltene Arten erkannt werden
WISSEN = {
    ("Miniaturen", "Orks"): "ork orks orc orcs goblin gobbo gretchin squig nob warboss boyz choppa waaagh",
    ("Miniaturen", "Space Marines"): "marine marines astartes primaris intercessor terminator dreadnought librarian chaplain redemptor ultramarine templar",
    ("Miniaturen", "Chaos"): "chaos khorne nurgle tzeentch slaanesh daemon demon cultist heretic plague berserker",
    ("Miniaturen", "Necrons"): "necron necrons scarab cryptek overlord",
    ("Miniaturen", "Tau"): "tau crisis battlesuit kroot stealth",
    ("Miniaturen", "Tyraniden"): "tyranid tyranids genestealer hive carnifex termagant broodcoven",
    ("Miniaturen", "Adeptus Custodes"): "custodes custodian",
    ("Miniaturen", "Adeptus Mechanicus"): "mechanicus skitarii admech servitor",
    ("Miniaturen", "Fantasy"): "elf dwarf wizard skeleton zombie dragon knight undead lich vampire dungeon dnd",
    ("Miniaturen", "Bases und Gelände"): "terrain ruins scenery scatter barricade gelände ruine",
    ("Cosplay", "Star Wars"): "mandalorian trooper clone jedi lightsaber vader stormtrooper",
    ("Cosplay", "Zubehör"): "buckle strap elastic",
    ("Funktional", "Gridfinity"): "gridfinity",
    ("Funktional", "Multiboard"): "multiboard multiconnect",
    ("Funktional", "Drucker und Kalibrierung"): "calibration benchy temperature tower retraction bambu ams nozzle spool filament tolerance kalibrierung",
    ("Funktional", "Server und Netzwerk"): "rack raspberry switch router ethernet ssd hdd nas patch keystone unifi",
    ("Funktional", "Werkzeug"): "tool wrench drill screwdriver bit bits plier clamp werkzeug bohrer",
    ("Funktional", "Haushalt"): "kitchen hook holder hanger clip bottle küche halter haken",
    ("Deko", "Sonstiges"): "vase planter figurine lamp ornament statue decoration keychain christmas",
    ("Deko", "Kinder"): "toy puzzle fidget kids spielzeug",
    ("Deko", "Schmuck"): "ring necklace earring pendant bracelet",
}


def woerter(m, namen):
    """Merkmale eines Modells: {Wort: Gewicht}. namen = Dateipfade innerhalb des Modells."""
    w = Counter()
    for t in _teile(m["path"].split("/")[-1]):
        w[t] = 3.0
    z = Counter()
    for n in namen[:400]:
        z.update(set(_teile(n.rsplit(".", 1)[0])))
    for t, k in z.items():
        w[t] += 0.5 + 0.5 * min(1, k / max(1, len(namen)) * 2)
    e = Counter(ext(n) for n in namen if ext(n) not in IMAGE)
    for k in ("lys", "chitubox", "3mf", "step", "ctb"):
        if e[k]:
            w["#" + k] = 1.0
    if any(SUP.search(n) and not UNSUP.search(n) for n in namen):
        w["#stuetzen"] = 1.5
    w["#teile" + str(min(4, int(math.log10(max(1, len(namen))) * 2)))] = .7
    if m.get("by"):
        w["#von " + m["by"]] = 2.0
    return w


def _teile(s):
    out = []
    for t in tokens(s):
        for x in re.findall(r"[a-zäöüß]+|\d+k\b", t.lower()):
            if len(x) > 2 and x not in EGAL:
                out.append(x[:-1] if len(x) > 4 and x.endswith("s") and not x.endswith("ss") else x)
    return out


class Lerner:
    """Ridge-Klassifikation über gewichtete Wörter. Die Sicherheit ist nachgemessen:
    Jedes vorhandene Modell wird einmal so eingeordnet, als wäre es neu, und die
    Trefferquote bei ähnlich großem Abstand zum Zweitbesten ist die Sicherheit."""

    def __init__(self, beispiele, lam=LAM):
        """beispiele: [((Bereich, Art), {Wort: Gewicht})]"""
        B = list(beispiele)
        self.echt = len(B)
        B += [(k, {x: 1.0}) for k, t in WISSEN.items() for x in dict.fromkeys(_teile(t))]
        df = Counter(x for _, w in B for x in w)
        self.idf = {x: math.log(1 + len(B) / n) for x, n in df.items()}
        self.nr = {x: i for i, x in enumerate(df)}
        self.X = np.stack([self._vektor(w) for _, w in B]).astype("f4")
        # Allgemeinwissen zählt weniger als deine eigene Ordnung
        g = np.array([1.0] * self.echt + [.35] * (len(B) - self.echt))
        K = self.X @ self.X.T + np.diag(lam / g)
        self.inv = np.linalg.inv(K)
        self.stufen = [self._stufe([k[0] for k, _ in B]), self._stufe([k for k, _ in B])]

    def _vektor(self, w):
        v = np.zeros(len(self.nr))
        for x, g in w.items():
            if x in self.nr:
                v[self.nr[x]] = g * self.idf[x]
        n = math.sqrt(sum((g * self.idf.get(x, 6)) ** 2 for x, g in w.items()))
        return v / n if n else v

    def _stufe(self, y):
        namen = sorted(set(y))
        Y = np.array([[1.0 if a == n else 0.0 for n in namen] for a in y])
        A = self.inv @ Y
        loo = (Y - A / np.diag(self.inv)[:, None])[: self.echt]  # Vorhersage ohne das Modell selbst
        o = np.sort(loo, 1)
        return namen, A, o[:, -1] - o[:, -2], np.array([namen[i] == a for i, a in zip(loo.argmax(1), y)])

    def _sicher(self, abstand, st):
        _, _, ab, ok = st
        # nächste 40 Vergleichsfälle mit höchstens etwa so großem Abstand
        o = np.argsort(np.abs(ab - abstand))[:40]
        return float((ok[o].sum() + .5) / (len(o) + 1)) if len(ok) >= 40 else 0.0

    def fragen(self, w):
        """-> (Bereich, Art, Sicherheit Bereich, Sicherheit Art, wichtigste Wörter)"""
        v = self._vektor(w)
        k = self.X @ v
        (na, A, *_), (nb, B, *_) = self.stufen
        p, q = k @ A, k @ B
        a = na[int(p.argmax())]
        art = max((i for i, n in enumerate(nb) if n[0] == a), key=lambda i: q[i])
        s1 = self._sicher(float(np.sort(p)[-1] - np.sort(p)[-2]), self.stufen[0])
        s2 = self._sicher(float(q[art] - np.delete(q, art).max()), self.stufen[1])
        g = v * (self.X.T @ B[:, art])
        gut = [x for x, i in self.nr.items() if g[i] > .02 and x[0] != "#"]
        return a, nb[art][1], s1, min(s1, s2), sorted(gut, key=lambda x: -g[self.nr[x]])[:3]
