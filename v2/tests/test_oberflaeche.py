import os
import re
from collections import Counter


def test_kennungen_sind_eindeutig():
    """Zwei Bereiche mit derselben id überschreiben sich gegenseitig, sobald beide offen sind."""
    with open(os.path.join(os.path.dirname(__file__), "..", "app", "static", "app.js"), encoding="utf-8") as f:
        n = Counter(re.findall(r'\bid="([\w-]+)"', f.read()))
    assert [k for k, v in n.items() if v > 1 and k != "roll"] == []  # roll: je Reiter einmal, nie gleichzeitig


def test_jeder_knopf_hat_eine_aktion():
    """Beim Umbauen bleibt sonst leicht ein Knopf ohne Wirkung zurück."""
    with open(os.path.join(os.path.dirname(__file__), "..", "app", "static", "app.js"), encoding="utf-8") as f:
        s = f.read()
    knoepfe = set(re.findall(r"knopf\('([\w-]+)'", s)) | set(re.findall(r'data-a="([\w-]+)"', s))
    aktionen = set(re.findall(r"(?:^  |[,;] )'?([\w-]+)'?: (?:async )?\(", s[s.index("const TUN = {"):s.index("\ndocument.addEventListener('click'")], re.M))
    assert knoepfe - aktionen == set() and "tab" in knoepfe
