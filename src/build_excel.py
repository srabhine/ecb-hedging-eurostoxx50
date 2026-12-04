"""Builds excel/ECB_hedge_tool.xlsx: every result is a live Excel formula on editable inputs."""
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.worksheet.datavalidation import DataValidation

import hedge as h

OUT = Path(__file__).resolve().parents[1] / "excel" / "ECB_hedge_tool.xlsx"
cfg = h.Config()
mkt = h.load_market(cfg)

BLUE = Font(color="1F4FBF")
BOLD = Font(bold=True)
TITLE = Font(bold=True, size=14)
HEAD = PatternFill("solid", fgColor="1F2A44")
INPUT = PatternFill("solid", fgColor="FFF6D6")
LINE = Border(bottom=Side(style="thin", color="D0CFC8"))

wb = Workbook()
inp = wb.active
inp.title = "Inputs"
cmp_ = wb.create_sheet("Comparison")
calc = wb.create_sheet("Calc")
prof = wb.create_sheet("Expiry_profile")
chain = wb.create_sheet("Chain")


def header(ws, row, values, col=1):
    for i, v in enumerate(values):
        c = ws.cell(row, col + i, v)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center")


def put(ws, ref, value, fmt=None, edit=False):
    c = ws[ref]
    c.value = value
    if fmt:
        c.number_format = fmt
    if edit:
        c.font, c.fill = BLUE, INPUT
    return c


def widths(ws, **w):
    for k, v in w.items():
        ws.column_dimensions[k].width = v


# ----------------------------------------------------------------- Chain (market data)
st = pd.read_csv(h.DATA / "oesx_settlements_20261203.csv", sep=";")
st = st[st.expiry == "2026-12-18"].set_index("strike").put_settle
header(chain, 1, ["Strike", "Put bid", "Put ask", "Call bid", "Call ask", "Put mid", "Call mid",
                  "Implied vol (OTM mid, solved in Python)", "Put settle 3 Dec"])
for i, (k, row) in enumerate(mkt.chain.iterrows(), start=2):
    for j, v in enumerate([k, row.p_bid, row.p_ask, row.c_bid, row.c_ask], start=1):
        c = chain.cell(i, j, float(v))
        c.font = BLUE
    chain.cell(i, 6, f"=(B{i}+C{i})/2")
    chain.cell(i, 7, f"=(D{i}+E{i})/2")
    c = chain.cell(i, 8, float(row.iv)); c.number_format, c.font = "0.00%", BLUE
    chain.cell(i, 9, float(st.loc[k])).font = BLUE
last = len(mkt.chain) + 1
widths(chain, A=10, B=10, C=10, D=10, E=10, F=10, G=10, H=24, I=16)
chain.freeze_panes = "B2"


def look(col, strike_ref):
    return f"INDEX(Chain!${col}$2:${col}${last},MATCH({strike_ref},Chain!$A$2:$A${last},0))"


rows_atm = [int(mkt.chain.index.get_loc(k)) + 2 for k in (6200, 6225, 6250)]

# ----------------------------------------------------------------- Inputs
put(inp, "A1", "EURO STOXX 50 hedge around ECB, 17 Dec 2026: inputs").font = TITLE
put(inp, "A2", "Yellow cells are editable. Everything else recalculates.")
header(inp, 3, ["Parameter", "Value", "Note"])
items = [
    (4, "Portfolio notional (EUR)", cfg.notional, "#,##0", "Beta 1 to the index"),
    (5, "Premium budget (bp)", cfg.budget_bp, "0.0", "Same for both strategies"),
    (6, "Long put strike", cfg.k_long, "0", "Must exist on sheet Chain"),
    (7, "Short put strike (spread)", cfg.k_short, "0", "Must be below the long strike"),
    (8, "Contract multiplier (EUR/pt)", cfg.multiplier, "0", "OESX"),
    (9, "Short rate (EUR STR)", cfg.rate, "0.000%", "Secondary source"),
    (10, "Valuation time (CET)", pd.Timestamp(cfg.valuation).to_pydatetime(), "dd/mm/yyyy hh:mm", "Quote time (delayed)"),
    (11, "ECB day close (CET)", pd.Timestamp(cfg.event_close).to_pydatetime(), "dd/mm/yyyy hh:mm", "Decision 14:15"),
    (12, "Hedge expiry (CET)", pd.Timestamp(cfg.expiry).to_pydatetime(), "dd/mm/yyyy hh:mm", "If changed, prices become model prices"),
    (13, "Expiry of the quoted chain", pd.Timestamp(cfg.expiry).to_pydatetime(), None, None),
    (14, "Price source (Executable / Mid / Manual)", "Executable", None, "Executable = buy ask, sell bid"),
    (15, "Manual premium: long put (pts)", 38.1, "0.00", "Used if Manual"),
    (16, "Manual premium: short put (pts)", 9.6, "0.00", "Used if Manual"),
    (17, "Extra slippage per leg (pts)", 0.0, "0.00", "Added to cost of every leg"),
    (18, "Walk-away: minimum spread coverage", cfg.min_coverage, "0%", "Fraction of notional"),
]
for r, label, val, fmt, note in items:
    put(inp, f"A{r}", label)
    put(inp, f"B{r}", val, fmt, edit=r != 13)
    put(inp, f"C{r}", note)
inp["B13"].number_format = "dd/mm/yyyy hh:mm"
put(inp, "A20", "Forward (put-call parity)")
terms = ",".join(f"Chain!A{r}+(Chain!G{r}-Chain!F{r})*EXP(B9*(B13-B10)/365)" for r in rows_atm)
put(inp, "B20", f"=AVERAGE({terms})", "#,##0.00")
put(inp, "A21", "Spot implied by forward")
put(inp, "B21", "=B20*EXP(-B9*(B13-B10)/365)", "#,##0.00")
put(inp, "A22", "Time to hedge expiry (years)")
put(inp, "B22", "=(B12-B10)/365", "0.0000")
put(inp, "A23", "Time left after ECB close (years)")
put(inp, "B23", "=MAX(B12-B11,0)/365", "0.0000")
put(inp, "A24", "Input check")
put(inp, "B24", '=IF(AND(B7<B6,B12>=B11,B10<B11),"OK","CHECK strikes / dates")').font = BOLD

header(inp, 26, ["Key", "Scenario", "3M EUR STR (bp)", "1Y EUR STR (bp)", "Index move (%)", "Implied vol shift (pts)", "Story"])
for i, sc in enumerate(h.SCENARIOS):
    r = 27 + i
    put(inp, f"A{r}", sc.key)
    put(inp, f"B{r}", sc.name)
    for col, v in zip("CDEF", (sc.str_3m_bp, sc.str_1y_bp, sc.spot_pct, sc.vol_pts)):
        put(inp, f"{col}{r}", v, "+0.0;-0.0;0.0", edit=True)
    put(inp, f"G{r}", sc.story)
widths(inp, A=40, B=30, C=20, D=17, E=16, F=22, G=90)

for ref, formula in (("B6", f"=Chain!$A$2:$A${last}"), ("B7", f"=Chain!$A$2:$A${last}"),
                     ("B14", '"Executable,Mid,Manual"')):
    dv = DataValidation(type="list", formula1=formula, allow_blank=False, showErrorMessage=True)
    inp.add_data_validation(dv)
    dv.add(ref)


# ----------------------------------------------------------------- Calc: legs
def bs_put(F, K, T, v, r):
    d1 = f"((LN({F}/{K})+0.5*({v})^2*{T})/(({v})*SQRT({T})))"
    return f"EXP(-{r}*{T})*({K}*NORMSDIST(-({d1}-({v})*SQRT({T})))-{F}*NORMSDIST(-{d1}))"


put(calc, "A1", "Legs at inception").font = TITLE
header(calc, 2, ["Item", "Long put", "Short put"])
labels = ["Strike", "Implied vol", "Model price today", "Bid", "Ask", "Mid", "Price used (pts)",
          "Half spread", "d1", "Delta", "Gamma", "Vega (per vol pt)", "Theta (per day)"]
for i, l in enumerate(labels, start=3):
    put(calc, f"A{i}", l)
S, r_, T = "Inputs!$B$21", "Inputs!$B$9", "Inputs!$B$22"
same = "Inputs!$B$12=Inputs!$B$13"
for col, kref, manual, side in (("B", "Inputs!$B$6", "Inputs!$B$15", 1), ("C", "Inputs!$B$7", "Inputs!$B$16", -1)):
    put(calc, f"{col}3", f"={kref}")
    put(calc, f"{col}4", "=" + look("H", f"{col}3"), "0.00%")
    put(calc, f"{col}5", "=" + bs_put(f"{S}*EXP({r_}*{T})", f"{col}3", T, f"{col}4", r_), "0.00")
    half_chain = f"({look('C', col + '3')}-{look('B', col + '3')})/2"
    put(calc, f"{col}6", f"=IF({same},{look('B', col + '3')},MAX({col}5-{half_chain},0))", "0.00")
    put(calc, f"{col}7", f"=IF({same},{look('C', col + '3')},{col}5+{half_chain})", "0.00")
    put(calc, f"{col}8", f"=({col}6+{col}7)/2", "0.00")
    exe = f"{col}7" if side > 0 else f"{col}6"
    base = f'IF(Inputs!$B$14="Mid",{col}8,IF(Inputs!$B$14="Manual",{manual},{exe}))'
    put(calc, f"{col}9", f"={base}{'+' if side > 0 else '-'}Inputs!$B$17", "0.00")
    put(calc, f"{col}10", f"=({col}7-{col}6)/2", "0.00")
    put(calc, f"{col}11", f"=(LN({S}/{col}3)+({r_}+0.5*{col}4^2)*{T})/({col}4*SQRT({T}))", "0.0000")
    d1, d2 = f"{col}11", f"({col}11-{col}4*SQRT({T}))"
    pdf = f"(EXP(-0.5*{d1}^2)/SQRT(2*PI()))"
    put(calc, f"{col}12", f"=NORMSDIST({d1})-1", "0.000")
    put(calc, f"{col}13", f"={pdf}/({S}*{col}4*SQRT({T}))", "0.000000")
    put(calc, f"{col}14", f"={S}*{pdf}*SQRT({T})/100", "0.00")
    put(calc, f"{col}15", f"=(-{S}*{pdf}*{col}4/(2*SQRT({T}))+{r_}*{col}3*EXP(-{r_}*{T})*NORMSDIST(-{d2}))/365", "0.00")

# ----------------------------------------------------------------- Comparison: cost & greeks
put(cmp_, "A1", "Unhedged vs put vs put spread, same premium budget").font = TITLE
header(cmp_, 3, ["Cost", "Unhedged", "Put", "Put spread"])
cost_labels = ["Premium per unit (pts)", "Contracts (rounded down)", "Premium paid (EUR)", "Premium (bp of portfolio)",
               "Notional covered", "Cost of 100% cover (bp)"]
for i, l in enumerate(cost_labels, start=4):
    put(cmp_, f"A{i}", l)
for col, prem in (("C", "Calc!$B$9"), ("D", "Calc!$B$9-Calc!$C$9")):
    put(cmp_, f"{col}4", f"={prem}", "0.00")
    put(cmp_, f"{col}5", f"=IF({col}4>0,ROUNDDOWN(Inputs!$B$4*Inputs!$B$5/10000/({col}4*Inputs!$B$8),0),0)", "#,##0")
    put(cmp_, f"{col}6", f"={col}5*{col}4*Inputs!$B$8", "#,##0")
    put(cmp_, f"{col}7", f"={col}6/Inputs!$B$4*10000", "0.0")
    put(cmp_, f"{col}8", f"={col}5*Inputs!$B$8*Inputs!$B$21/Inputs!$B$4", "0.0%")
    put(cmp_, f"{col}9", f"={col}4/Inputs!$B$21*10000", "0.0")
for r in range(4, 10):
    put(cmp_, f"B{r}", 0 if r < 8 else (0 if r == 8 else "n/a"))

header(cmp_, 11, ["Greeks today", "Unhedged", "Put", "Put spread"])
greek_rows = [(12, "Hedge cash delta (EUR m)", 12, "{n}*Inputs!$B$8*Inputs!$B$21/1000000", "0.00"),
              (14, "Gamma: delta change per 1% move (EUR m)", 13, "{n}*Inputs!$B$8*Inputs!$B$21^2*0.01/1000000", "0.00"),
              (15, "Vega (EUR per vol point)", 14, "{n}*Inputs!$B$8", "#,##0"),
              (16, "Theta (EUR per day)", 15, "{n}*Inputs!$B$8", "#,##0")]
for row, label, crow, scale, fmt in greek_rows:
    put(cmp_, f"A{row}", label)
    put(cmp_, f"B{row}", 0, fmt)
    put(cmp_, f"C{row}", f"=Calc!$B${crow}*" + scale.format(n="C$5"), fmt)
    put(cmp_, f"D{row}", f"=(Calc!$B${crow}-Calc!$C${crow})*" + scale.format(n="D$5"), fmt)
put(cmp_, "A13", "Net delta, % of portfolio")
put(cmp_, "B13", 1, "0.0%")
for col in "CD":
    put(cmp_, f"{col}13", f"=1+{col}12*1000000/Inputs!$B$4", "0.0%")

# ----------------------------------------------------------------- Calc: scenarios
put(calc, "A18", "Scenario revaluation (exit at model value less half spread)").font = TITLE
header(calc, 19, ["Key", "Index after", "Rate after", "F after", "Vol long", "Vol short", "Long value at ECB close",
                  "Short value at ECB close", "Long at expiry", "Short at expiry"])
n = len(h.SCENARIOS)
for i in range(n):
    r, s = 20 + i, 27 + i
    put(calc, f"A{r}", f"=Inputs!A{s}")
    put(calc, f"B{r}", f"=Inputs!$B$21*(1+Inputs!E{s}/100)", "#,##0.0")
    put(calc, f"C{r}", f"=Inputs!$B$9+Inputs!C{s}/10000", "0.000%")
    put(calc, f"D{r}", f"=B{r}*EXP(C{r}*Inputs!$B$23)", "#,##0.0")
    put(calc, f"E{r}", f"=MAX($B$4+Inputs!F{s}/100,0.03)", "0.00%")
    put(calc, f"F{r}", f"=MAX($C$4+Inputs!F{s}/100,0.03)", "0.00%")
    for col, k, vol, half, side in (("G", "$B$3", f"E{r}", "$B$10", 1), ("H", "$C$3", f"F{r}", "$C$10", -1)):
        model = bs_put(f"D{r}", k, "Inputs!$B$23", vol, f"C{r}")
        exit_ = f"-{half}" if side > 0 else f"+{half}"
        put(calc, f"{col}{r}",
            f"=IF(Inputs!$B$23>0,MAX({model}{exit_},0),MAX({k}-B{r},0))", "0.00")
    put(calc, f"I{r}", f"=MAX($B$3-B{r},0)", "0.00")
    put(calc, f"J{r}", f"=MAX($C$3-B{r},0)", "0.00")
widths(calc, A=24, B=16, C=16, D=12, E=11, F=11, G=22, H=22, I=15, J=15)


def block(top, title, long_col, short_col):
    header(cmp_, top, [title, "Unhedged", "Put", "Put spread", "Index move (%)"])
    for i in range(n):
        r, c, s = top + 1 + i, 20 + i, 27 + i
        put(cmp_, f"A{r}", f'=Inputs!A{s}&". "&Inputs!B{s}')
        port = f"Inputs!$B$4*Inputs!E{s}/100"
        put(cmp_, f"B{r}", f"={port}/Inputs!$B$4*10000", "+#,##0;-#,##0;0")
        put(cmp_, f"C{r}", f"=({port}+$C$5*Inputs!$B$8*(Calc!{long_col}{c}-$C$4))/Inputs!$B$4*10000", "+#,##0;-#,##0;0")
        put(cmp_, f"D{r}", f"=({port}+$D$5*Inputs!$B$8*(Calc!{long_col}{c}-Calc!{short_col}{c}-$D$4))/Inputs!$B$4*10000", "+#,##0;-#,##0;0")
        put(cmp_, f"E{r}", f"=Inputs!E{s}", "+0.0;-0.0")
        for col in "ABCDE":
            cmp_[f"{col}{r}"].border = LINE


block(18, "Net P&L at ECB close (bp)", "G", "H")
block(26, "Net P&L at expiry, index unchanged after ECB (bp)", "I", "J")

header(cmp_, 34, ["Decision levels", "Value", "Move from today"])
levels = [
    (35, "Long strike (protection starts)", "=Inputs!B6"),
    (36, "Short strike (spread stops compensating)", "=Inputs!B7"),
    (37, "Put break-even at expiry", "=Inputs!B6-C4"),
    (38, "Put spread break-even at expiry", "=Inputs!B6-D4"),
    (39, "Index level below which the put beats the spread", "=Inputs!B6-(Inputs!B6-Inputs!B7)*D5/C5"),
]
for r, label, f in levels:
    put(cmp_, f"A{r}", label)
    put(cmp_, f"B{r}", f, "#,##0")
    put(cmp_, f"C{r}", f"=B{r}/Inputs!$B$21-1", "0.00%")
put(cmp_, "A40", "Maximum payout of the spread (EUR)")
put(cmp_, "B40", "=D5*Inputs!B8*(Inputs!B6-Inputs!B7)", "#,##0")
put(cmp_, "A41", "Walk-away spread debit (pts)")
put(cmp_, "B41", "=Inputs!B4*Inputs!B5/10000/(Inputs!B18*Inputs!B4/Inputs!B21)", "0.00")
put(cmp_, "A42", "Verdict on current spread price")
put(cmp_, "B42", '=IF(D4<=B41,"Within limit: trade the spread","Too expensive: do not trade the spread")').font = BOLD
put(cmp_, "A43", "Stress move for the put-preference test (%)")
put(cmp_, "B43", -10, "0.0", edit=True)
put(cmp_, "A44", "Spread debit above which the put wins at that move (pts)")
put(cmp_, "B44", "=IF(Inputs!B21*(1+B43/100)<Inputs!B7,C4*(Inputs!B6-Inputs!B7)/(Inputs!B6-Inputs!B21*(1+B43/100)),C4)", "0.00")
widths(cmp_, A=52, B=20, C=18, D=18, E=16)

chart = BarChart()
chart.title = "Net P&L at ECB close (bp)"
chart.add_data(Reference(cmp_, min_col=2, max_col=4, min_row=18, max_row=18 + n), titles_from_data=True)
chart.set_categories(Reference(cmp_, min_col=1, min_row=19, max_row=18 + n))
for s, color in zip(chart.series, ("8A8984", "2A78D6", "EB6834")):
    s.graphicalProperties.solidFill = color
chart.width, chart.height = 24, 10
chart.legend.position = "b"
chart.x_axis.delete = chart.y_axis.delete = False
chart.x_axis.tickLblPos = "low"
cmp_.add_chart(chart, "G3")

# ----------------------------------------------------------------- Expiry profile
header(prof, 1, ["Index move (%)", "Index level", "Unhedged", "Put", "Put spread"])
moves = [x / 2 for x in range(-24, 13)]
for i, m_ in enumerate(moves, start=2):
    put(prof, f"A{i}", m_, "0.0")
    put(prof, f"B{i}", f"=Inputs!$B$21*(1+A{i}/100)", "#,##0")
    put(prof, f"C{i}", f"=A{i}*100", "0")
    put(prof, f"D{i}", f"=C{i}+Comparison!$C$5*Inputs!$B$8*(MAX(Inputs!$B$6-B{i},0)-Comparison!$C$4)/Inputs!$B$4*10000", "0")
    put(prof, f"E{i}", f"=C{i}+Comparison!$D$5*Inputs!$B$8*(MAX(Inputs!$B$6-B{i},0)-MAX(Inputs!$B$7-B{i},0)-Comparison!$D$4)/Inputs!$B$4*10000", "0")
widths(prof, A=16, B=14, C=12, D=12, E=12)
line = LineChart()
line.title = "Net P&L at expiry (bp)"
line.add_data(Reference(prof, min_col=3, max_col=5, min_row=1, max_row=len(moves) + 1), titles_from_data=True)
line.set_categories(Reference(prof, min_col=1, min_row=2, max_row=len(moves) + 1))
for s, color in zip(line.series, ("8A8984", "2A78D6", "EB6834")):
    s.graphicalProperties.line.solidFill = color
    s.graphicalProperties.line.width = 25000
    s.smooth = False
line.width, line.height = 22, 11
line.x_axis.title, line.y_axis.title = "Index move (%)", "bp"
line.x_axis.delete = line.y_axis.delete = False
line.x_axis.tickLblPos = "low"
line.x_axis.tickLblSkip = 4
line.legend.position = "b"
prof.add_chart(line, "G2")

for ws in (inp, cmp_, calc):
    ws.sheet_view.showGridLines = False
    ws.page_setup.orientation = "landscape"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
wb.active = 1
OUT.parent.mkdir(exist_ok=True)
wb.save(OUT)
print("saved", OUT.name)
