"""Builds the two charts shown in the README."""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

import hedge as h

OUT = Path(__file__).resolve().parents[1] / "assets"
OUT.mkdir(exist_ok=True)
cfg = h.Config()
mkt = h.load_market(cfg)
for name, draw, size in (("scenarios", lambda ax: h.plot_scenarios(mkt, cfg, "ABCD", ax=ax,
                          labels=["A. Hawkish surprise\nindex -5.0%", "B. Priced-in hike\nindex +0.5%",
                                  "C. Dovish surprise\nindex +2.5%", "D. Dovish sell-off\nindex -4.0%"]), (9, 3.8)),
                         ("expiry_profile", lambda ax: h.plot_expiry(mkt, cfg, ax=ax), (9, 4))):
    fig, ax = plt.subplots(figsize=size, dpi=160)
    draw(ax)
    fig.tight_layout()
    fig.savefig(OUT / f"{name}.png", facecolor="white")
    plt.close(fig)
