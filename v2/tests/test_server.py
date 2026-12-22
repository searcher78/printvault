import io
import os
import struct
import sys
import time
import zipfile

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))


def stl(n=1):
    d = b"".join(struct.pack("<12fH", 0, 0, 1, 0, 0, 0, 10 * n, 0, 0, 0, 10, 5, 0) for _ in range(3))
    return b"\0" * 80 + struct.pack("<I", 3) + d


@pytest.fixture(scope="module")
def c(tmp_path_factory):
    from starlette.testclient import TestClient
    t = tmp_path_factory.mktemp("pv")
    f = t / "files" / "Miniaturen" / "Orks" / "Boß & Söhne"
    f.mkdir(parents=True)
    (f / "Kopf.stl").write_bytes(stl())
    (f / "Arm.stl").write_bytes(stl(2))
    (f / "kaputt.stl").write_bytes(b"\0" * 300)
    import main
    main.FILES, main.DATA = str(t / "files"), str(t / "data")
    main.THUMBS, main.EIGENE, main.KERNE = str(t / "data/v"), str(t / "data/e"), 1
    with TestClient(main.app) as c:
        for _ in range(50):
            if c.get("/api/status").json()["dateien"]:
                break
            time.sleep(.1)
        yield c


def test_ablauf(c):
    m = c.get("/api/bibliothek").json()["m"][0]
    P = {p[1]: p for p in c.get("/api/teile").json()[str(m["i"])]}
    assert m["n"] == "Boß & Söhne" and set(P) == {"Kopf", "Arm", "Kaputt"}
    # einzeln: Originaldatei, mehrere: ZIP
    u = c.post("/api/paket", json={"modell": m["i"], "dateien": [P["Kopf"][0]]}).json()["url"]
    assert c.get("/" + u).content == stl()
    u = c.post("/api/paket", json={"modell": m["i"], "dateien": [P["Kopf"][0], P["Arm"][0]]}).json()["url"]
    z = zipfile.ZipFile(io.BytesIO(c.get("/" + u).content))
    assert z.testzip() is None and z.read("Arm.stl") == stl(2) and len(z.namelist()) == 2


def test_bilder(c):
    m = c.get("/api/bibliothek").json()["m"][0]
    ids = {p[1]: p[0] for p in c.get("/api/teile").json()[str(m["i"])]}
    ende = time.time() + 40
    while time.time() < ende and c.get(f"/bild/{ids['Kaputt']}.webp").status_code == 503 or c.get(f"/bild/{ids['Kopf']}.webp").status_code == 503:
        time.sleep(.2)
    assert c.get(f"/bild/{ids['Kopf']}.webp").headers["content-type"] == "image/webp"
    assert c.get(f"/bild/{ids['Kaputt']}.webp").status_code == 404


def test_aendern(c):
    i = c.get("/api/bibliothek").json()["m"][0]["i"]
    assert c.post(f"/api/modell/{i}", json={"n": "Boss", "w": 5}).json()["n"] == "Boss"
    assert c.post(f"/api/modell/{i}", json={"n": None}).json()["n"] == "Boß & Söhne"
    assert c.post(f"/api/modell/{i}", json={"pfad": "x"}).status_code == 400
    assert c.post(f"/api/modell/{i}", content="{}").status_code == 415
    assert c.post("/api/paket", json={"modell": i, "dateien": [99999]}).status_code == 400
    assert c.get("/laden/99999/x").status_code == 404


def test_foto(c):
    from PIL import Image
    i = c.get("/api/bibliothek").json()["m"][0]["i"]
    b = io.BytesIO()
    Image.new("RGB", (900, 600), "red").save(b, "JPEG")
    h = {"Content-Type": "image/jpeg", "X-Printvault": "1"}
    assert c.post(f"/api/modell/{i}/foto", content=b.getvalue(), headers=h).json()["eigen"]
    assert c.get(f"/eigen/{i}.webp").status_code == 200
    assert c.post(f"/api/modell/{i}/foto", content=b"nix", headers=h).status_code == 400
