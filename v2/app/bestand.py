"""Doppeltes im Bestand: Was liegt schon einsortiert mehrfach da?

Verglichen wird nur der Inhalt. Gleiche Dateien sind oft Absicht (dieselbe Waffe in
mehreren Bausätzen), deshalb wird getrennt: ganze Modelle, Kopien im selben Modell
und Teile, die sich mehrere Modelle teilen. Hier wird nur gerechnet, nichts verändert.
"""
import hashlib
import re
from collections import Counter, defaultdict

from teile import ext, stuetzen

AB = .8  # so viel eines Modells muss in einem anderen stecken, damit es als doppelt gilt
KOPIE = re.compile(r"(?:[\s_\-]*(?:\(\d+\)|(?<![a-z])(?:copy|kopie)(?![a-z])))+$", re.I)


def ohne_kopie(name):
    """„Kopf - Copy (2).stl“ und „kopf.stl“ heißen gleich."""
    e = ext(name)
    s = name[: -len(e) - 1] if e else name
    return re.sub(r"[\W_]+", "", KOPIE.sub("", s)).lower() or s, e


def auswerten(modelle, seit):
    """modelle: {id: [(Datei, Pfad im Modell, Größe, Prüfsumme oder None)]}, seit: {id: Importdatum}"""
    gleich = defaultdict(list)
    for i, fs in modelle.items():
        for f, rel, g, h in fs:
            if h and g:
                gleich[g, h].append((i, f, rel))
    gleich = {k: v for k, v in gleich.items() if len(v) > 1}

    # 1. Modelle, die fast ganz in einem anderen stecken
    paar = defaultdict(lambda: [0, 0])  # (a, b): wie viele Dateien von a gibt es auch in b
    for (g, _), v in gleich.items():
        n = Counter(i for i, _, _ in v)
        for a in n:
            for b in n:
                if a != b:
                    paar[a, b][0] += n[a]
                    paar[a, b][1] += n[a] * g
    rang = lambda i: (len(modelle[i]), -seit.get(i, 0), -i)  # bei Gleichstand gilt das jüngere als Kopie
    beste, erklaert = {}, set()
    for (a, b), (n, g) in paar.items():
        if rang(a) < rang(b) and n >= AB * len(modelle[a]):
            erklaert.add(frozenset((a, b)))
            if a not in beste or (n, rang(b)) > (beste[a][1], rang(beste[a][0])):
                beste[a] = (b, n, g)
    ganz = [dict(k=f"m{a}-{b}", a=a, b=b, da=n, von=len(modelle[a]), g=g) for a, (b, n, g) in beste.items()]

    # 2. Kopien im selben Modell
    innen, weg = defaultdict(dict), set()
    for k, v in gleich.items():
        je = defaultdict(list)
        for i, f, rel in v:
            je[i].append((f, rel))
        for i, fs in je.items():
            if len(fs) > 1:
                innen[i][k] = fs
    kopien = []
    for i, gruppen in innen.items():
        wo, inhalt = defaultdict(list), defaultdict(set)
        for f, rel, g, h in modelle[i]:
            d = rel.rpartition("/")[0]
            wo[d].append((g, h))
            inhalt[d].add((g, h))
        ordner, doppelt = [], set()
        for a in sorted(wo, key=lambda d: (len(wo[d]), -len(d), d)):
            if len(wo[a]) < 2 or not all(k in gruppen for k in wo[a]):
                continue
            for b in sorted(wo, key=lambda d: (-len(wo[d]), d)):
                # Mit und ohne Stützen sind zwei Fassungen, auch wenn einzelne Dateien darin gleich sind
                if a != b and b not in doppelt and inhalt[a] <= inhalt[b] and {stuetzen(a + "/"), stuetzen(b + "/")} != {0, 1}:
                    ordner.append([a, b, len(wo[a])])
                    doppelt.add(a)
                    break
        dateien, mehr, zaehlt = [], 0, []
        for (g, h), fs in sorted(gruppen.items(), key=lambda x: -x[0][0]):
            uebrig = [x for x in fs if x[1].rpartition("/")[0] not in doppelt]
            n = len(fs) - len(uebrig)
            namen = defaultdict(list)
            for f, rel in uebrig:
                namen[rel.rpartition("/")[0], ohne_kopie(rel.rpartition("/")[2])].append(rel)
            for L in namen.values():
                if len(L) > 1:
                    dateien.append(sorted(L, key=lambda r: (len(r), r)))
                    n += len(L) - 1
            if n:
                mehr += n * g
                zaehlt.append(f"{h}{n}")
                weg.add((i, g, h))
        if zaehlt:
            sig = hashlib.sha1("".join(sorted(zaehlt)).encode()).hexdigest()[:10]
            kopien.append(dict(k=f"k{i}-{sig}", i=i, g=mehr, ordner=ordner, dateien=dateien[:60], n=len(dateien)))

    # 3. Gemeinsame Teile: alles Übrige
    rest = defaultdict(lambda: [0, 0])
    for (g, h), v in gleich.items():
        ms = frozenset(i for i, _, _ in v)
        if len(ms) == 1:
            if (min(ms), g, h) in weg or len({stuetzen(rel) for _, _, rel in v}) == len(v):
                continue
        elif ms in erklaert:
            continue
        rest[ms][0] += 1
        rest[ms][1] += g * (len(v) - 1)
    return dict(ganz=sorted(ganz, key=lambda x: -x["g"]), kopien=sorted(kopien, key=lambda x: -x["g"]),
                teile=sorted(([sorted(ms), n, g] for ms, (n, g) in rest.items()), key=lambda x: -x[2]))
