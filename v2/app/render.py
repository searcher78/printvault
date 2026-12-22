"""Vorschaubilder ohne Grafikkarte: STL, OBJ, 3MF und STEP mit numpy zeichnen.

Große Netze werden häppchenweise gezeichnet, damit der Speicher klein bleibt.
"""
import io
import os
import re
import struct
import sys
import tempfile
import zipfile
import xml.etree.ElementTree as ET

import numpy as np
from PIL import Image, ImageOps

Image.MAX_IMAGE_PIXELS = 200_000_000
OUT = 400
STUECK = 200_000
MAX_PUNKTE = 3_000_000


def _stl(p):
    size = os.path.getsize(p)
    with open(p, "rb") as f:
        kopf = f.read(84)
    n = struct.unpack("<I", kopf[80:84])[0] if len(kopf) == 84 else 0
    if n and size >= 84 + 50 * n and not (kopf[:5] == b"solid" and size != 84 + 50 * n):
        a = np.fromfile(p, np.dtype([("n", "<f4", 3), ("v", "<f4", (3, 3)), ("a", "<u2")]), n, offset=84)
        return a["v"]
    if not kopf.lstrip()[:5].lower() == b"solid":
        raise ValueError("STL ist beschädigt oder unvollständig")
    v = []
    with open(p, "rb") as f:
        for zeile in f:
            zeile = zeile.strip()
            if zeile.startswith(b"vertex"):
                v.append([float(x) for x in zeile.split()[1:4]])
    return np.array(v[: len(v) // 3 * 3], "f4").reshape(-1, 3, 3)


def _obj(p):
    V, F = [], []
    with open(p, errors="ignore") as f:
        for z in f:
            if z.startswith("v "):
                V.append([float(x) for x in z.split()[1:4]])
            elif z.startswith("f "):
                i = [int(x.split("/")[0]) for x in z.split()[1:]]
                i = [x - 1 if x > 0 else len(V) + x for x in i]
                F += [(i[0], i[a], i[a + 1]) for a in range(1, len(i) - 1)]
    T = np.array(V, "f4")[np.array(F, int)]
    return np.stack([T[..., 0], -T[..., 2], T[..., 1]], -1)  # OBJ steht üblicherweise auf der y-Achse


def _matrix(s):
    m = np.eye(4)
    if s:
        m[:, :3] = np.array([float(x) for x in s.split()]).reshape(4, 3)
    return m


def _3mf(p):
    """Alle Netze einer 3MF an ihrem Platz auf der Druckplatte."""
    netze, teile, plan = {}, {}, []
    with zipfile.ZipFile(p) as z:
        if sum(i.file_size for i in z.infolist() if i.filename.endswith(".model")) > 1_500_000_000:
            raise ValueError("3MF zu groß")
        for name in (n for n in z.namelist() if n.endswith(".model")):
            V, F, oid = [], [], None
            with z.open(name) as f:
                for ev, e in ET.iterparse(f, ("start", "end")):
                    t = e.tag.rsplit("}", 1)[-1]
                    if ev == "start":
                        if t == "object":
                            oid = ("/" + name.lstrip("/"), e.get("id"))
                            V, F = [], []
                        continue
                    if t == "vertex":
                        V.append((float(e.get("x")), float(e.get("y")), float(e.get("z"))))
                    elif t == "triangle":
                        F.append((int(e.get("v1")), int(e.get("v2")), int(e.get("v3"))))
                    elif t in ("component", "item"):
                        pfad = next((v for k, v in e.attrib.items() if k.endswith("}path")), "/" + name.lstrip("/"))
                        eintrag = ((pfad, e.get("objectid")), _matrix(e.get("transform")))
                        plan.append(eintrag) if t == "item" else teile.setdefault(oid, []).append(eintrag)
                    elif t == "mesh" and F:
                        netze[oid] = np.array(V, "f4")[np.array(F)]
                    if t not in ("mesh", "object"):
                        e.clear()
    out = []

    def rein(oid, m, tief=0):
        if oid in netze:
            out.append((netze[oid] @ m[:3, :3] + m[3, :3]).astype("f4"))
        for o, k in teile.get(oid, []) if tief < 8 else []:
            rein(o, k @ m, tief + 1)

    for o, m in plan:
        rein(o, m)
    return np.concatenate(out or list(netze.values()))


def _step(p):
    import cascadio
    import trimesh
    with tempfile.TemporaryDirectory() as d:
        cascadio.step_to_glb(p, d + "/o.glb", 0.1, 0.5)
        return np.asarray(trimesh.load(d + "/o.glb", force="mesh").triangles, "f4") * 1000


def netz(p):
    e = p.rsplit(".", 1)[-1].lower()
    T = {"stl": _stl, "obj": _obj, "3mf": _3mf, "step": _step, "stp": _step}[e](p)
    if not len(T):
        raise ValueError("leeres Netz")
    return T


def bild_aus_3mf(p):
    try:
        with zipfile.ZipFile(p) as z:
            c = [n for n in z.namelist() if n.lower().endswith(".png") and re.search(r"thumbnail|plate_1\.png|cover|top_1", n.lower())]
            c.sort(key=lambda n: (not n.endswith("plate_1.png"), n))
            for n in c:
                im = Image.open(io.BytesIO(z.read(n))).convert("RGBA")
                g = np.asarray(im.resize((64, 64)))
                sicht = g[..., 3] > 40
                # zu kleine, leere oder fast schwarze Bilder lieber selbst zeichnen
                if min(im.size) >= 128 and sicht.any() and g[..., :3].std() > 4 and g[sicht][:, :3].max(1).mean() > 60:
                    return im
    except (OSError, zipfile.BadZipFile, KeyError):
        pass
    return None


def _achsen(az, el):
    a, e = np.radians(az), np.radians(el)
    Rz = np.array([[np.cos(a), -np.sin(a), 0], [np.sin(a), np.cos(a), 0], [0, 0, 1]])
    return np.array([[1, 0, 0], [0, np.sin(e), np.cos(e)], [0, np.cos(e), -np.sin(e)]]) @ Rz  # rechts, oben, Tiefe


BLICKE = [(-32, 16), (-15, 60), (148, 16), (58, 16)]


def blick(T, rng, vorrang=1.25):
    """Die Richtung mit den meisten sichtbaren Einzelheiten; die übliche Ansicht hat Vorrang."""
    n = len(T)
    P = np.asarray(T[np.sort(rng.integers(0, n, 60_000))] if n > 60_000 else T, "f4")
    N = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
    A = np.linalg.norm(N, axis=1)
    if not A.sum() > 0:
        return BLICKE[0]
    i = rng.choice(len(P), 60_000, p=A / A.sum())
    a, b = rng.random((2, len(i), 1), "f4")
    f = a + b > 1
    a, b = np.where(f, 1 - a, a), np.where(f, 1 - b, b)
    q = P[i, 0] + a * (P[i, 1] - P[i, 0]) + b * (P[i, 2] - P[i, 0])
    N = N[i] / A[i, None]
    wert = []
    s = 72
    for az, el in BLICKE:
        M = _achsen(az, el)
        r, m = q @ M.T, N @ M.T
        lo, hi = r[:, :2].min(0), r[:, :2].max(0)
        xy = ((r[:, :2] - lo) / max((hi - lo).max(), 1e-9) * (s - 1)).astype(int)
        k = xy[:, 1] * s + xy[:, 0]
        o = np.lexsort((r[:, 2], k))
        k, m = k[o], m[o]
        e = np.r_[True, k[1:] != k[:-1]]
        G = np.zeros((s * s, 3))
        G[k[e]] = np.where(m[e][:, 2:] > 0, -m[e], m[e])
        G = G.reshape(s, s, 3)
        voll = (G != 0).any(2)
        dx = np.linalg.norm(G[:, 1:] - G[:, :-1], axis=2)[voll[:, 1:] & voll[:, :-1]]
        dy = np.linalg.norm(G[1:] - G[:-1], axis=2)[voll[1:] & voll[:-1]]
        wert.append(dx.sum() + dy.sum())
    b = int(np.argmax(wert))
    return BLICKE[b] if wert[b] > vorrang * wert[0] else BLICKE[0]


def zeichne(T, art="", S=OUT * 2):
    """Netz -> (RGBA-Bild, Maße in mm). art: "liegt" (Figurenteil auf dem Rücken) oder "base"."""
    rng = np.random.default_rng(1)
    n = len(T)
    lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
    for i in range(0, n, STUECK):
        t = np.asarray(T[i:i + STUECK]).reshape(-1, 3)
        t = t[np.isfinite(t).all(1)]
        if len(t):
            lo, hi = np.minimum(lo, t.min(0)), np.maximum(hi, t.max(0))
    if not np.isfinite(lo).all():
        raise ValueError("keine gültigen Punkte")
    d = hi - lo
    if art == "liegt" and d[2] < max(d[0], d[1]):
        az, el = BLICKE[1]
    else:
        az, el = blick(T, rng, 1 if art == "base" else 1.25)
    M = _achsen(az, el).astype("f4")
    mitte = ((lo + hi) / 2).astype("f4")
    plo, phi = np.full(2, np.inf), np.full(2, -np.inf)
    for i in range(0, n, STUECK):
        q = (np.asarray(T[i:i + STUECK]).reshape(-1, 3) - mitte) @ M[:2].T
        q = q[np.isfinite(q).all(1)]
        if len(q):
            plo, phi = np.minimum(plo, q.min(0)), np.maximum(phi, q.max(0))
    sc = S * .86 / max((phi - plo).max(), 1e-6)
    Z, I = np.full(S * S, 1e9, "f4"), np.zeros((S * S, 3), "f4")
    for i in range(0, n, STUECK):
        t = np.asarray(T[i:i + STUECK], "f4")
        t = t[np.isfinite(t).all((1, 2))]
        P = (t - mitte) @ M.T
        P[..., :2] = (P[..., :2] - ((plo + phi) / 2).astype("f4")) * sc + S / 2
        P[..., 2] *= sc
        N = np.cross(P[:, 1] - P[:, 0], P[:, 2] - P[:, 0])
        A = np.linalg.norm(N, axis=1)
        ok = A > 1e-9
        P, N, A = P[ok], N[ok] / A[ok, None], A[ok]
        N = np.where(N[:, 2:] > 0, -N, N)
        anz = np.minimum(np.ceil(np.abs(N[:, 2]) * A / 2 * 9 + 1), 8 * S * S).astype(np.int64)
        cs, st = np.cumsum(anz), 0
        while st < len(P):
            en = max(st + 1, int(np.searchsorted(cs, (cs[st - 1] if st else 0) + MAX_PUNKTE)))
            j = np.repeat(np.arange(st, en), anz[st:en])
            a, b = rng.random(len(j), "f4"), rng.random(len(j), "f4")
            f = a + b > 1
            a[f], b[f] = 1 - a[f], 1 - b[f]
            q = P[j, 0] + a[:, None] * (P[j, 1] - P[j, 0]) + b[:, None] * (P[j, 2] - P[j, 0])
            x, y = q[:, 0].astype(int), (S - 1 - q[:, 1]).astype(int)
            g = (x >= 0) & (x < S) & (y >= 0) & (y < S)
            k, z, j = (y * S + x)[g], q[g, 2], j[g]
            o = np.lexsort((z, k))
            k, z, j = k[o], z[o], j[o]
            e = np.r_[True, k[1:] != k[:-1]][: len(k)]
            k, z, j = k[e], z[e], j[e]
            c = z < Z[k]
            Z[k[c]], I[k[c]] = z[c], N[j[c]]
            st = en
    Z, I = Z.reshape(S, S), I.reshape(S, S, 3)
    mk = Z < 1e8
    if not mk.any():
        raise ValueError("nichts zu sehen")

    def licht(v):
        v = np.array(v, "f4")
        return np.clip(I @ (v / np.linalg.norm(v)), 0, 1)

    zf = np.where(mk, Z, Z[mk].max())
    weich = np.asarray(Image.fromarray(zf).resize((S // 8, S // 8), Image.BOX).resize((S, S), Image.BICUBIC))
    ao = np.clip(1 - (zf - weich) / (S * .09), .45, 1.12)
    h = (.24 + .78 * licht([-.5, .75, -.7]) + .22 * licht([.9, .1, -.35])) * ao
    col = np.clip(h[..., None] * np.array([214, 210, 202]), 0, 255)
    im = Image.fromarray(np.dstack([col, mk * 255]).astype("u1"), "RGBA").resize((S // 2, S // 2), Image.LANCZOS)
    return im, [round(float(x), 1) for x in hi - lo]


def _rgb565(a):
    return np.stack([(a >> 11) << 3, (a >> 5 & 63) << 2, (a & 31) << 3], -1).astype("u1")


def bild_aus_druckdatei(p):
    """Das Vorschaubild, das Chitubox in fertige Druckdateien (CTB, GOO) schreibt."""
    with open(p, "rb") as f:
        if p.lower().endswith(".goo"):
            f.seek(0xC4 + 116 * 116 * 2)
            a = np.frombuffer(f.read(290 * 290 * 2), ">u2").reshape(290, 290)
        else:
            k = struct.unpack("<21I", f.read(84))
            # neue Dateien: Bild direkt hinter dem Einstellungsblock, ältere: Verweis im Kopf
            f.seek(k[1] + k[2] if k[0] == 0x12FD0107 else k[15])
            b, h, wo, n = struct.unpack("<4I", f.read(16))
            if not (0 < b <= 2000 and 0 < h <= 2000 and n <= 4 * b * h):
                raise ValueError("kein Vorschaubild in der Druckdatei")
            f.seek(wo)
            d, a, i = np.frombuffer(f.read(n // 2 * 2), "<u2").tolist(), [], 0
            while i < len(d) and len(a) < b * h:
                x, m = d[i], 1
                if x & 32 and i + 1 < len(d):  # Farbe mit Wiederholung
                    i += 1
                    m += d[i] & 4095
                a += [x & 0xFFDF] * m
                i += 1
            a = np.array((a + [0] * (b * h))[: b * h], "u2").reshape(h, b)
    return Image.fromarray(_rgb565(a)).convert("RGBA")


def grund(s=OUT):
    y = np.linspace(0, 1, s)[:, None, None]
    a = np.array([58, 63, 68]) * (1 - y) + np.array([34, 37, 41]) * y
    return Image.fromarray(np.broadcast_to(a, (s, s, 3)).astype("u1")).convert("RGBA")


def _einpassen(im):
    k = im.getbbox()
    im = im.crop(k) if k else im
    im = ImageOps.contain(im, (int(OUT * .94),) * 2, Image.LANCZOS)
    b = grund()
    b.alpha_composite(im, ((OUT - im.width) // 2, (OUT - im.height) // 2))
    return b


def _foto(p):
    im = ImageOps.exif_transpose(Image.open(p)).convert("RGBA")
    w, h = im.size
    s = min(w, h)
    o = (h - s) // 3
    b = grund()
    b.alpha_composite(im.crop(((w - s) // 2, o, (w - s) // 2 + s, o + s)).resize((OUT, OUT), Image.LANCZOS))
    return b


def vorschau(quelle, ziel, art=""):
    """Ein Vorschaubild schreiben. Gibt die Maße zurück, soweit bekannt."""
    e, masse = quelle.rsplit(".", 1)[-1].lower(), None
    if e in ("jpg", "jpeg", "png", "webp", "avif", "gif"):
        b = _foto(quelle)
    elif e in ("ctb", "goo"):
        b = bild_aus_druckdatei(quelle).resize((OUT, OUT), Image.LANCZOS)
    else:
        im = bild_aus_3mf(quelle) if e == "3mf" else None
        if im:
            b = _einpassen(im)
        else:
            im, masse = zeichne(netz(quelle), art)
            b = grund()
            b.alpha_composite(im)
    tmp = f"{ziel}.{os.getpid()}.tmp"
    b.convert("RGB").save(tmp, "WEBP", quality=84)
    os.replace(tmp, ziel)
    return masse


if __name__ == "__main__":
    print(vorschau(*sys.argv[1:4]))
