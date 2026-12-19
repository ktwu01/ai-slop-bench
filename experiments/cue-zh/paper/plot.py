import re
from pathlib import Path

import pandas as pd

P = Path(__file__).resolve().parent


def get(s):
    d = pd.read_csv(P.parent / "results" / ("blocks" + s + ".csv"))
    return d[(d.name == "fixture_copy") & (d.family != "All")].set_index("family")


a, b = get(""), get("_reword")
fig = [
    '<svg width="100%" viewBox="0 0 640 184" style="font:12px Lato" role="img" aria-label="Frozen model choice accuracy by family">'
]
for i, (lab, c) in enumerate([("Base", "#006e69"), ("Reworded", "#ad4c24")]):
    x = 235 + i * 110
    fig.append(
        f'<circle cx="{x}" cy="13" r="4.5" fill="{c}"/><text x="{x + 10}" y="17">{lab}</text>'
    )
for v in [50, 60, 70, 80, 90, 100]:
    x = 160 + (v - 50) * 8
    fig.append(
        f'<path d="M{x} 30 V160" stroke="#d1dde2"/><text x="{x}" y="177" text-anchor="middle">{v}%</text>'
    )
for i, label in enumerate(
    [
        "Contrast",
        "Metadiscourse",
        "Reassurance",
        "Repetition",
        "Significance",
        "Ending",
        "Question",
    ]
):
    f = "S" + str(i + 1)
    y = 39 + i * 19
    xv = [160 + (df.loc[f, "accuracy"] * 100 - 50) * 8 for df in [a, b]]
    fig.append(
        f'<text x="5" y="{y + 4}">{f}   {label}</text><path d="M{xv[0]} {y} H{xv[1]}" stroke="#99a8b1" stroke-width="2.5"/>'
    )
    for j, c in enumerate(["#006e69", "#ad4c24"]):
        fig.append(
            f'<circle cx="{xv[j]}" cy="{y}" r="{6 if j == 0 else 3.7}" fill="{c}"/>'
        )
    fig.append(
        f'<text x="635" y="{y + 4}" text-anchor="end" fill="#994224">{b.loc[f, "accuracy"] * 100:.1f}%</text>'
    )
fig.append("</svg>")
p = P / "manuscript.html"
s = p.read_text()
p.write_text(
    re.sub(
        '<div id="family">.*?</div>', '<div id="family">' + "".join(fig) + "</div>", s
    )
)
