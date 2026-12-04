"""Builds the one-page client note (reports/ECB_hedge_client_note.pdf). All figures come from hedge.py."""
from io import BytesIO
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

import hedge as h

OUT = Path(__file__).resolve().parents[1] / "reports" / "ECB_hedge_client_note.pdf"
c = h.Config()
m = h.load_market(c)
unh, put, spr = h.strategies(m, c)
ct = h.cost_table(m, c)
lv = h.key_levels(m, c)
ev = h.scenario_pnl(m, c)
ex = h.scenario_pnl(m, c, horizon="expiry")
now = h.scenario_pnl(m, c, horizon="instant")
g = h.greeks_table(m, c)
_, week = h.implied_week_moves(c)
thr10 = h.put_preference_threshold(m, -10, c)
atm = float(m.chain.loc[6250, "iv"])
week_sd = week["implied_sd_move_%"].iloc[1]

INK, MUTED = colors.HexColor("#1a1a19"), colors.HexColor("#6b6a65")
NAVY, TINT, RULE = colors.HexColor("#1f2a44"), colors.HexColor("#f3f2ec"), colors.HexColor("#d9d8d2")
base = ParagraphStyle("b", fontName="Helvetica", fontSize=8.4, leading=10.8, textColor=INK)
title = ParagraphStyle("t", parent=base, fontName="Helvetica-Bold", fontSize=13.2, leading=16, textColor=NAVY)
kicker = ParagraphStyle("k", parent=base, fontSize=7.4, textColor=MUTED)
head = ParagraphStyle("h", parent=base, fontName="Helvetica-Bold", fontSize=9.2, textColor=NAVY, spaceBefore=6, spaceAfter=2)
small = ParagraphStyle("s", parent=base, fontSize=6.5, leading=8, textColor=MUTED)
cell = ParagraphStyle("c", parent=base, fontSize=7.8, leading=9.4)
bullet = ParagraphStyle("bu", parent=base, leftIndent=8, bulletIndent=0, spaceAfter=1.2)
P = Paragraph
WIDTH = A4[0] - 26 * mm

story = [
    P("HEDGING STRATEGY NOTE · FICTIONAL MANDATE · PRICES AS OF 4 DECEMBER 2026, c. 14:46 CET (DELAYED) · SAMMY RABHINE", kicker),
    Spacer(1, 3),
    P(f"EUR {c.notional/1e6:.0f}m EURO STOXX 50 into the 17 December ECB: buy the {c.k_long}/{c.k_short} put spread", title),
    Spacer(1, 5),
]
reco = (f"<b>Recommendation.</b> Buy <b>{spr.contracts:,} OESX 18 Dec {c.k_long}/{c.k_short} put spreads</b> at a limit of "
        f"<b>{spr.premium:.1f} points</b> (buy at ask, sell at bid): <b>EUR {ct.premium_EUR['Put spread']/1e3:.0f}k, "
        f"{ct.premium_bp['Put spread']:.0f} bp</b>, covering {ct['notional_covered_%']['Put spread']:.0f}% of notional. "
        f"Upside is kept, less the premium. <b>Walk away above {lv['walkaway_debit_pts']:.1f} points</b>: "
        f"the same budget would then cover less than {c.min_coverage:.0%} of the portfolio.")
t = Table([[P(reco, ParagraphStyle("r", parent=base, fontSize=9.2, leading=12.4))]], colWidths=[WIDTH])
t.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, -1), TINT), ("LINEBEFORE", (0, 0), (0, -1), 3, colors.HexColor("#eb6834")),
                       ("LEFTPADDING", (0, 0), (-1, -1), 9), ("TOPPADDING", (0, 0), (-1, -1), 5), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)]))
story += [t, P("Set-up", head),
    P(f"Deposit rate 2.50%; third-party OIS trackers put the probability of a 25 bp hike on 17 December near 97-99%, so the "
      f"risk is the guidance, not the move. The 18 December forward is {m.forward:,.0f} (implied spot {m.spot:,.0f}), "
      f"at-the-money implied volatility {atm:.1%}. Between the 11 and 18 December expiries, 3 December settlements imply a "
      f"one-standard-deviation index move of only {week_sd:.1f}% for the ECB week. The hedge also spans the 8-9 December FOMC.", base),
    P("Net portfolio P&amp;L at the ECB-day close (premium included)", head)]

fig, ax = plt.subplots(figsize=(7.25, 2.35), dpi=220)
labels = [f"A. Hawkish surprise\n1Y rate +25 bp, index -5.0%\nimplied vol +6",
          f"B. Priced-in hike\n1Y rate 0 bp, index +0.5%\nimplied vol -2",
          f"C. Dovish surprise\n1Y rate -25 bp, index +2.5%\nimplied vol -2.5",
          f"D. Inverse test: dovish\n1Y rate -35 bp, index -4.0%\nimplied vol +7"]
h.plot_scenarios(m, c, "ABCD", ax=ax, labels=labels)
for item in ax.get_xticklabels():
    item.set_fontsize(6.8)
fig.tight_layout(pad=0.2)
buf = BytesIO(); fig.savefig(buf, format="png"); plt.close(fig); buf.seek(0)
story.append(Image(buf, width=WIDTH, height=WIDTH * 2.35 / 7.25))

story.append(P("Cost and risk, same premium budget", head))
def f(v): return f"{v:+,.0f}"
rows = [
    ["", "Unhedged", f"{c.k_long} put", f"{c.k_long}/{c.k_short} put spread"],
    ["Premium, points / contracts", "-", f"{put.premium:.1f} / {put.contracts:,}", f"{spr.premium:.1f} / {spr.contracts:,}"],
    ["Premium, bp / notional covered", "0 / 0%", f"{ct.premium_bp['Put']:.0f} / {ct['notional_covered_%']['Put']:.0f}%", f"{ct.premium_bp['Put spread']:.0f} / {ct['notional_covered_%']['Put spread']:.0f}%"],
    ["Net delta today (% of notional)", "100%", f"{g['net_delta_%_notional']['Put']:.0f}%", f"{g['net_delta_%_notional']['Put spread']:.0f}%"],
    ["Gamma (EUR m delta per 1% move)", "0", f"{g['gamma_EURm_per_1%']['Put']:.1f}", f"{g['gamma_EURm_per_1%']['Put spread']:.1f}"],
    ["Vega / theta (EUR per vol pt / per day)", "0 / 0", f"{g.vega_EUR_per_volpt['Put']/1e3:.0f}k / {g.theta_EUR_per_day['Put']/1e3:.0f}k", f"{g.vega_EUR_per_volpt['Put spread']/1e3:.0f}k / {g.theta_EUR_per_day['Put spread']/1e3:.0f}k"],
    ["Scenario A, bp: ECB close / expiry", f"{f(ev['Unhedged']['A'])} / {f(ex['Unhedged']['A'])}", f"{f(ev['Put']['A'])} / {f(ex['Put']['A'])}", f"{f(ev['Put spread']['A'])} / {f(ex['Put spread']['A'])}"],
    ["Same shock hitting today, bp", f(now['Unhedged']['A']), f(now['Put']['A']), f(now['Put spread']['A'])],
    ["Stress: index -10%, vol +14, bp", f(ev['Unhedged']['S']), f(ev['Put']['S']), f(ev['Put spread']['S'])],
]
t = Table(rows, colWidths=[WIDTH * 0.37, WIDTH * 0.17, WIDTH * 0.21, WIDTH * 0.25])
t.setStyle(TableStyle([("FONT", (0, 0), (-1, -1), "Helvetica", 7.8), ("FONT", (0, 0), (-1, 0), "Helvetica-Bold", 7.8),
                       ("TEXTCOLOR", (0, 0), (-1, -1), INK), ("BACKGROUND", (3, 0), (3, -1), TINT),
                       ("LINEBELOW", (0, 0), (-1, 0), 0.9, NAVY), ("LINEBELOW", (0, 1), (-1, -1), 0.4, RULE),
                       ("ALIGN", (1, 0), (-1, -1), "RIGHT"), ("TOPPADDING", (0, 0), (-1, -1), 1.6), ("BOTTOMPADDING", (0, 0), (-1, -1), 2.2)]))
story += [t, P("Main residual risk", head),
    P(f"<b>The protection stops at {c.k_short} ({lv['short_strike_move_%']:.1f}%).</b> The spread pays at most EUR "
      f"{lv['spread_max_payout_EUR']/1e6:.2f}m; below that the portfolio loses with the market again, and below "
      f"<b>{lv['crossover_level']:,.0f} ({lv['crossover_move_%']:.1f}%)</b> the outright put would have done better. "
      f"The first {abs(lv['long_strike_move_%']):.1f}% of any fall is unprotected, and break-even at expiry is "
      f"{lv['spread_breakeven']:,.0f} ({lv['spread_breakeven_move_%']:.1f}%). A sharp fall before the meeting would be "
      f"only partly offset at first, because the short leg gains value too.", base),
    P("What would change our view", head),
    P(f"<b>Crash protection becomes the priority:</b> buy {put.contracts:,} {c.k_long} puts instead. At a -10% move the put "
      f"wins whenever the spread costs more than {thr10:.1f} points (now {spr.premium:.1f}).", bullet, bulletText="•"),
    P(f"<b>The spread debit exceeds {lv['walkaway_debit_pts']:.1f} points:</b> do not trade it; revisit strikes, budget "
      f"or reduce equity exposure.", bullet, bulletText="•"),
    P(f"<b>Losing {c.budget_bp:.0f} bp in the likely case is unacceptable:</b> do not hedge with premium. In base case B either structure "
      f"expires worthless; the market-implied probability of settling below {c.k_long} is only about {lv['rn_prob_below_long_%']:.0f}%.", bullet, bulletText="•"),
    Spacer(1, 5),
    P("Data: Eurex OESX delayed bid/ask, 18 Dec 2026 expiry, retrieved 4 Dec 2026; settlements of 3 Dec for the implied weekly move; "
      "EUR STR 2.444% and hike probabilities from third-party sites. Spot and forward derived from put-call parity. Black-76 with "
      "strike-by-strike implied vol and a parallel vol shock; ECB-close exit at model value less half the current bid-ask; expiry "
      "figures assume no further index move. Beta of 1, no dividends, fees or market impact. Scenarios are judgmental, not forecasts. "
      "Illustrative academic work, not investment advice.", small),
]
OUT.parent.mkdir(exist_ok=True)
doc = SimpleDocTemplate(str(OUT), pagesize=A4, leftMargin=13 * mm, rightMargin=13 * mm, topMargin=10 * mm, bottomMargin=9 * mm,
                        title="Hedging a EURO STOXX 50 portfolio around the December 2026 ECB meeting", author="Sammy Rabhine")
pages = []
doc.build(story, onFirstPage=lambda *a: pages.append(1), onLaterPages=lambda *a: pages.append(1))
print("pages:", len(pages))
