"""Surface nominations only. Half-open offsets into the original string."""

import json
import re
from pathlib import Path

markers = json.loads(
    (Path(__file__).resolve().parent / "data/markers_zh.json").read_text()
)
B = markers["boundary"]
BODY = "[^" + B[1:] + "*?"
S1 = re.compile(
    "|".join(
        "(?:" + a + ")" + BODY + B + "?(?:" + b + ")" for a, b in markers["contrasts"]
    )
)
S2 = re.compile("|".join(map(re.escape, markers["prefaces"])))


def spans(s):
    pos = []
    clean = []
    for i, c in enumerate(s):
        if c == "\n" or not c.isspace():
            pos.append(i)
            clean.append(c)
    norm = "".join(clean)
    for family, pat in [("s1", S1), ("s2", S2)]:
        for m in pat.finditer(norm):
            yield family, pos[m.start()], pos[m.end() - 1] + 1


def stats(s):
    z = list(spans(s))
    return {
        "n": len("".join(s.split())),
        "s1": sum(t[0] == "s1" for t in z),
        "s2": sum(t[0] == "s2" for t in z),
        "cue": len(z),
        "hit": int(bool(z)),
    }
