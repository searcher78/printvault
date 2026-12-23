"""Ordner einlesen: welche Ordner sind Modelle, was steckt darin. Es wird nur gelesen."""
import os
import re

from teile import CAD, IMAGE, MESH, SLICER, STRUKTUR, SUP, UNSUP, WORTE, ext, nat, stuetzen, teile, tokens

BEREICHE = {"Miniaturen": "Miniaturen", "Cosplay": "Cosplay", "Deko und Spielzeug": "Deko", "Funktional": "Funktional",
            "Druckplatten (Resin-Stick)": "Druckplatten"}
OFFEN = ("00_Eingang", "_Prüfen")          # erscheint unter „Zu klären“
IGNORIERT = ("_Duplikate", "00_Eingang/_Duplikate")
ARTEN = {  # bekannte Zwischenordner; neue werden an ihrem Inhalt erkannt
    "Miniaturen": "Space Marines|Chaos|Orks|Necrons|Tau|Tyraniden|Adeptus Custodes|Adeptus Mechanicus|Star Wars|Halo|Fantasy|Comics und Filme|Bases und Gelände",
    "Cosplay": "Warhammer 40k|Star Wars|Games und Filme|Zubehör",
    "Deko und Spielzeug": "Kinder|Schmuck|Star Wars",
    "Funktional": "Multiboard|Gridfinity|Haus|Haushalt|Werkzeug|Server und Netzwerk|Drucker und Kalibrierung|MuPiBox|Hobby und Bemalen",
}
ARTEN = {k: set(v.split("|")) for k, v in ARTEN.items()}
VON = [(a, b or a) for a, b in [("MrModulork", ""), ("Galactic Armory", ""), ("Ghamak", ""), ("Forbidden Prints", ""), ("MOXOMOR", ""),
       ("PiperMakes", ""), ("IO Butov", ""), ("Greytide", "Greytide Studio"), ("Galaad", "Galaad Miniatures"), ("C27", "C27 Studios"),
       ("skylue3d", ""), ("One Page Rules", ""), ("Dark Fire", "Dark Fire Designs"), ("Teccotoys", "")]]
SCHLECHT = re.compile(r"textur|logo|instruction|anleitung|scale|size|icon|banner", re.I)
GANZ = re.compile(r"assembl|complete|full[\W_]*(?:body|figure|model)|zusammen|merged|onepiece|one[\W_]piece", re.I)


def walk(root):
    """[(relativer Pfad, Größe, mtime)] und nicht lesbare Ordner."""
    out, zu = [], []
    stack = [""]
    while stack:
        d = stack.pop()
        try:
            with os.scandir(os.path.join(root, d)) as it:
                for e in it:
                    if e.name.startswith("."):
                        continue
                    rel = f"{d}/{e.name}" if d else e.name
                    if e.is_dir(follow_symlinks=False):
                        if rel not in IGNORIERT:
                            stack.append(rel)
                    elif e.is_file(follow_symlinks=False):
                        s = e.stat(follow_symlinks=False)
                        out.append((rel, s.st_size, int(s.st_mtime)))
        except OSError:
            zu.append(d)
    return out, zu


MONATE = set("january february april june july august september october november december januar februar märz juni juli oktober dezember".split())
MONATE_KURZ = set("jan feb mar march apr may mai jun jul aug sep sept oct okt nov dec dez".split())
SAMMLUNG = set("release releases bundle collection patreon monthly tribe tribes".split())
JAHR = re.compile(r"20[2-4]\d")


def sammelpaket(name):
    """Klingt der Ordner nach einem Monatspaket? Nur dann werden Unterordner zu eigenen Modellen."""
    t = {x.lower() for x in tokens(name)}
    return bool(t & MONATE or t & SAMMLUNG or t & MONATE_KURZ and any(JAHR.fullmatch(x) for x in t)
                or re.search(r"(?<!\d)(?:20[2-4]\d[-_. ](?:0[1-9]|1[0-2])|(?:0[1-9]|1[0-2])[-_. ]20[2-4]\d)(?!\d)", name))


def _kein_set(ordner):
    """Reine Struktur („STL“, „Supported“) oder ein Körperteil: Der Ordner darüber ist dann ein einzelnes Modell."""
    if STRUKTUR.match(ordner) or SUP.search(ordner) or UNSUP.search(ordner):
        return True
    t = [x for x in tokens(ordner) if not x.isdigit()]
    return bool(t) and all(any(p.fullmatch(x) for g, _, p in WORTE if g != "Bases") for x in t)


def aufteilen(oben, direkt, kinder):
    """Die Modellordner eines Monatspakets im Eingang, leer bei einem gewöhnlichen Modell.

    direkt und kinder zählen hier nur Ordner, in denen 3D-Dateien stecken: Ein Bild daneben stört nicht.
    """
    n, sammel = oben, sammelpaket(oben.split("/")[-1])
    while n not in direkt and len(kinder.get(n, ())) == 1:  # Ordner im Ordner ist nur Verpackung
        k = next(iter(kinder[n]))
        if _kein_set(k):
            return set()
        n, sammel = f"{n}/{k}", sammel or sammelpaket(k)

    def sets(d):
        k = kinder.get(d, ())
        return [f"{d}/{x}" for x in k] if d not in direkt and len(k) > 1 and not any(map(_kein_set, k)) else []
    out = set()
    for s in sets(n) if sammel else ():
        # Zwischenordner wie „Fahrzeuge“, in dem wieder fertige Sets liegen
        u = sets(s)
        fertig = [x for x in u if any(map(_kein_set, kinder.get(x, ())))]
        out |= set(u) if len(fertig) * 2 > len(u) else {s}
    return out


def modellpfad(rel, direkt, kinder, pakete):
    """Zu welchem Modell gehört eine Datei? -> (Modellpfad, Bereich, Art) oder None."""
    p = rel.split("/")
    if p[0] in IGNORIERT:
        return None
    if p[0] == "00_Eingang" and (sets := pakete.get("/".join(p[:2]))):
        m = next((m for i in range(3, len(p)) if (m := "/".join(p[:i])) in sets), None)
        return m and (m, "?", "")  # Bilder und Texte neben den Sets gehören zu keinem
    if p[0] == "00_Eingang" and len(p) > 3 and "/".join(p[:2]) not in direkt:
        # Monatspaket: mehrere Unterordner, die jeder für sich wie ein fertiges Set aufgebaut sind
        k = kinder.get("/".join(p[:2]), ())
        sets = [x for x in k if any(STRUKTUR.match(y) or SUP.search(y) or UNSUP.search(y) for y in kinder.get("/".join(p[:2] + [x]), ()))]
        if len(sets) > 1 and len(sets) * 2 >= len(k) and not any(STRUKTUR.match(x) or SUP.search(x) or UNSUP.search(x) for x in k):
            return "/".join(p[:3]), "?", ""
    if p[0] in OFFEN:
        return "/".join(p[:2]), "?", ""
    if len(p) == 1:
        return rel, "?", ""
    b = BEREICHE.get(p[0], p[0])
    if p[0] == "Druckplatten (Resin-Stick)" or len(p) == 2:
        return "/".join(p[:2]), b, "Sonstiges"
    zwei = "/".join(p[:2])
    art = p[1] in ARTEN.get(p[0], ()) or p[1].startswith("Eigene Figuren")
    if not art and zwei not in direkt:
        k = kinder.get(zwei, ())
        art = len(k) > 1 and not any(STRUKTUR.match(x) or SUP.search(x) or UNSUP.search(x) for x in k)
    return ("/".join(p[:3]), b, p[1]) if art else (zwei, b, "Sonstiges")


def ohne_werbung(n):
    """Kanalnamen wie „_t_me_kanal“ oder „@kanal“ entfernen. Bleibt nichts übrig, gilt der alte Name."""
    wo = r"(?:https?[\W_]*)?(?<![^\W_])(?:t|telegram)[._ ]me[._ /]+"
    s = re.sub(rf"^[\W_]*{wo}[^\W_]+", "", n, flags=re.I)       # vorn: nur das erste Wort ist der Kanal
    s = re.sub(rf"[\s_\-(\[]*{wo}\w+[)\]]*", "", s, flags=re.I)  # sonst gehört alles bis zum nächsten Leerzeichen dazu
    s = re.sub(r"[\s_\-(\[]*@\w{4,}[)\]]*", "", s).strip(" _-.")
    return s if re.search(r"[^\W\d_]{2}", s) else n


def anzeigename(ordner):
    n = re.sub(r"\.(?:%s)$" % "|".join(MESH | set(SLICER)), "", ordner, flags=re.I)
    n = re.sub(r"\s*\((?:%s)[^)]*\)" % "|".join(re.escape(a) for a, _ in VON), "", n)
    n = re.sub(r"[- ]model[_ ]files$", "", n)
    n = re.sub(r"\s+", " ", ohne_werbung(n).replace("_", " ")).strip()
    if re.fullmatch(r"[\w-]+", n) and n.count("-") > 2:
        n = n.replace("-", " ")
    return n[:1].upper() + n[1:] if n else ordner


def modelle(files):
    """files: [(id, rel, size)] -> Liste fertiger Modelle."""
    direkt, kinder = set(), {}
    for _, rel, _ in files:
        p = rel.split("/")
        direkt.add("/".join(p[:-1]))
        for i in range(1, len(p) - 1):
            kinder.setdefault("/".join(p[:i]), set()).add(p[i])
    d3, k3 = set(), {}
    for _, rel, _ in files:
        p = rel.split("/")
        if p[0] == "00_Eingang" and len(p) > 2 and ext(rel) in MESH | set(SLICER) | CAD:
            d3.add("/".join(p[:-1]))
            for i in range(2, len(p) - 1):
                k3.setdefault("/".join(p[:i]), set()).add(p[i])
    pakete = {o: aufteilen(o, d3, k3) for o in k3 if o.count("/") == 1}
    gr = {}
    for fid, rel, size in files:
        m = modellpfad(rel, direkt, kinder, pakete)
        if m:
            gr.setdefault(m, []).append((fid, rel[len(m[0]) + 1:] or rel.split("/")[-1], size))
    out = []
    for (pfad, b, art), fs in gr.items():
        T = teile(fs, pfad.split("/")[-1])
        bilder = [f for f in fs if ext(f[1]) in IMAGE]
        if not T and not bilder:
            continue  # nur Texte und Ähnliches
        bilder.sort(key=lambda f: (bool(SCHLECHT.search(f[1])), f[1].count("/"), ext(f[1]) == "gif", nat(f[1])))
        netz = [t for t in T if t["v"][0][1].lower() in MESH]
        ganz = [t for t in netz if GANZ.search(t["n"])]
        gross = sorted(netz, key=lambda t: -min(t["v"][0][3], 60_000_000))
        cover = [bilder[0][0]] if bilder else [ganz[0]["id"]] if ganz else [t["id"] for t in gross[:4]] if len(gross) > 2 else [t["id"] for t in gross[:1]]
        if not cover:
            cover = [t["id"] for t in T if t["v"][0][1] in ("CTB", "GOO")][:1]
        typ = {}
        for _, rel, _ in fs:
            e = ext(rel)
            k = "Bilder" if e in IMAGE else SLICER.get(e) or ("STEP" if e in ("step", "stp") else e.upper() if e in MESH | CAD else "Sonstige")
            typ[k] = typ.get(k, 0) + 1
        st = {stuetzen(rel) for _, rel, _ in fs if ext(rel) in MESH}
        by = next((v for a, v in VON if a.lower() in (pfad + " " + " ".join(f[1] for f in bilder[:20])).lower()), "")
        if any(k in typ for k in ("Lychee", "Chitubox")) or 1 in st:
            d = "SLA"
        elif b in ("Cosplay", "Funktional") or "3MF" in typ:
            d = "FDM"
        else:
            d = ""
        out.append(dict(path=pfad, n=anzeigename(pfad.split("/")[-1]), c=b, g=art, by=by, d=d, f=len(fs), size=sum(f[2] for f in fs),
                        s=int(1 in st), u=int(0 in st), x=sorted(typ.items(), key=lambda x: -x[1]), cover=cover, img=[f[0] for f in bilder[:8]], parts=T))
    return out
