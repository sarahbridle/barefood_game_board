"""Build a Virtualtabletop.io room for the Barefood game from the game's CSV files.

Usage (from the repo root):
    python vtt/make_room.py

Optional arguments: python vtt/make_room.py [library_folder] [output_folder]
By default it reads the CSVs in library/ and writes into vtt/.

Writes:
    barefood.vtt   upload this in VTT (Add game, then upload file)

The Google Sheet stays the master copy: re-export the CSVs with
library/load_shock_library.py, then run this script again.
"""

import html
import json
import math
import sys
import zipfile
from pathlib import Path

import pandas as pd

# Which "FSA status" values make it into the decks. Add "Reserve" here to include those.
INCLUDE_STATUS = {"Keep", "New", "Revise"}

# The "Barefood" title links here
WEBSITE = "https://rootandreason.org.uk/barefood-a-serious-game/"

# Starting (and maximum) tokens per stakeholder: (financial, political).
# Same values as gui/status.py in the Streamlit app.
STAKEHOLDERS = {
    "Finance": (4, 1),
    "Government": (0, 5),
    "Agri-tech & Bio-tech": (1, 1),
    "Food production": (2, 2),
    "Food distribution": (2, 2),
    "Retail": (2, 2),
    "Consumers + Third sector": (3, 0),
}
STAKEHOLDER_COLOURS = {"Finance": "#9ad47d", "Government": "#ebdb72"}

# Hover descriptions for the scales and stakeholder teams (from the game's rules sheet)
SCALE_INFO = {
    "aff": "Affordability of food for those deemed food insecure. This goes beyond a simple measure of food price as it considers incomes as well.",
    "ava": "Total food available in the UK to meet demand. Food produced and imported, and changes in diet or food waste can impact overall availability.",
    "suf": "Ratio of food produced domestically vs imported.",
    "res": "Transport, storage (including refrigeration), energy, farming inputs and cybersecurity impact the physical accessibility of food.",
    "tru": "The relationship between citizens and the food system, especially the trust between communities and business or government. Trust depends on both the quality of the information AND the likelihood of people believing it.",
    "unrest": "The violent injury of more than 30,000 people in one year, due to e.g. violent looting, strikes, demonstrations, or crime including hate crime (i.e. roughly one in 2000 people are injured, which is 10 times greater than the number of injuries in the London riots of 2011).",
}
STAKEHOLDER_INFO = {
    "Government": "You are a civil servant within the UK national government. You will need to decide what political leaning the current government in power has and how this impacts your decisions on which policy interventions to support.",
    "Finance": "You are a major bank who lends to the agriculture sector and wider food system. You are risk averse in that you need to show a return on the investment over a relatively short timeframe.",
    "Agri-tech & Bio-tech": "You are a high technology company that approaches the food system through the lens of opportunity. You see areas that need technology innovation to improve efficiency.",
    "Food production": "You can opt for two different food production stakeholders: a large national land owner who manages several farms with a diverse agricultural production base or a smaller and more local farm who focuses more on local supply chains.",
    "Food distribution": "You are a large logistics and distribution company looking to optimise how you move products around the UK. You focus on transport but also include warehousing and refrigeration.",
    "Retail": "You can opt for two different retail stakeholders: a multinational/national retailer with several stores in most cities and locations across the UK or a smaller retailer who focuses on local markets and builds links to try and have short supply chains.",
    "Consumers + Third sector": "You can opt for two different consumer/third sector stakeholders: people living with food insecurity or the average citizen of the UK. You can either play the consumers directly or through a third sector organisation that campaigns on their behalf.",
}

INDICATORS = [
    ("Food Affordability", "Food affordability", "aff"),
    ("Food Availability", "Food availability", "ava"),
    ("Self-Sufficiency", "Self-sufficiency", "suf"),
    ("Infrastructure Resilience", "Infrastructure resilience", "res"),
    ("Trust", "Trust", "tru"),
]

# (background, text colour) per effect symbol, from utils/cards.py
EFFECT_STYLE = {
    "–": ("#ffb4ba", "#842029"),
    "+": ("#93ffc2", "#0f5132"),
    "~": ("#ffecae", "#664d03"),
    "": ("#e2e3e5", "#41464b"),
}

CARD_W, CARD_H = 150, 240
MAX_SLOTS, SLOT_SIZE, SLOT_STEP, SLOT_Y = 4, 16, 17, 53
SLOT_X0 = {"f": 5, "p": 77}            # first financial / political slot on an intervention card
TOKEN = 18                              # token size; tokens snap one pixel up-left of a slot
FUNDED_CSS = ("border:4px solid #1fa84a;border-radius:8px;box-shadow:inset 0 0 14px #7fe39a,0 0 12px #1fa84a;"
              "box-sizing:border-box;pointer-events:none")
NOT_FUNDED_CSS = "display:none"
OFF_X = 2600                            # parking spot off the board for spent tokens
HOLDER_PAD = 4  # VTT's default dropOffsetX / dropOffsetY

widgets = {}


def add(w):
    widgets[w["id"]] = w
    return w


def label(id, x, y, w, h, text=None, css="", html_=None, layer=None):
    d = {"id": id, "x": x, "y": y, "width": w, "height": h, "movable": False, "css": css}
    if html_ is not None:
        d["html"] = html_
    else:
        d["text"] = text
    if layer is not None:
        d["layer"] = layer
    return add(d)


def token(id, kind, x, y, z):
    """A stakeholder's financial (yellow circle) or political (green square) token.
    homeX/homeY is where it goes back to; fly and fade let routines animate it into the bin."""
    look = ("border-radius:50%;background:#ffd400;border:1px solid #9a7d00" if kind == "fin"
            else "border-radius:3px;background:#34c759;border:1px solid #1d7a35")
    return add({"id": id, "x": x, "y": y, "width": TOKEN, "height": TOKEN, "z": z, "layer": 2,
                "tokenType": kind, "homeX": x, "homeY": y, "fly": "none", "fade": 1,
                "css": look + ";box-sizing:border-box;opacity:${PROPERTY fade};transition:${PROPERTY fly}"})


def hover_label(id, x, y, w, h, name, desc, place, text_css):
    """A name that shows a description box while the pointer is over it.
    The dotted underline and question-mark pointer hint that there is more to read.
    place: CSS offsets for the box relative to the name, e.g. {"right": "0", "bottom": "22px"}."""
    tip = {"display": "none", "position": "absolute", "width": "300px", "background": "white", "color": "black",
           "border": "1px solid #333", "border-radius": "6px", "padding": "8px 10px", "font-size": "12.5px",
           "line-height": "1.35", "font-weight": "normal", "text-align": "left", "text-decoration": "none",
           "box-shadow": "0 4px 14px rgba(0,0,0,0.3)", "white-space": "normal", "cursor": "default"}
    tip.update(place)
    return add({"id": id, "x": x, "y": y, "width": w, "height": h, "movable": False, "z": 700,
                "html": f"<span class='bf-name'>{html.escape(name)}</span>"
                        f"<div class='bf-tip'><b>{html.escape(name)}</b><br>{html.escape(desc)}</div>",
                "css": {
                    "inline": "overflow:visible;background:transparent;" + text_css,
                    " .bf-name": {"cursor": "help", "text-decoration": "underline dotted #555",
                                  "text-underline-offset": "3px"},
                    " .bf-name:hover": {"text-decoration-color": "black"},
                    " .bf-name:hover + .bf-tip": {"display": "block"},
                    ":hover": {"z-index": "2000000000 !important"},
                    " .bf-tip": tip,
                }})


def button(id, x, y, w, h, text, routine, css=""):
    return add({"type": "button", "id": id, "x": x, "y": y, "width": w, "height": h,
                "text": text, "css": css, "clickRoutine": routine})


def period(v):
    """A scenario's time period as shown on the board, starting with a capital (e.g. "Now \u2192 2030")."""
    t = clean(v)
    return t[:1].upper() + t[1:]


def clean(v):
    if v is None or (isinstance(v, float) and math.isnan(v)):
        return ""
    return str(v).strip()


# ---------------------------------------------------------------- cards

def card_type_props(row, kind):
    p = {"title": clean(row["title"]), "desc": clean(row["effects summary"])}
    for col, name, key in INDICATORS:
        sym = clean(row.get(col))
        if sym not in EFFECT_STYLE:
            sym = ""
        bg, fg = EFFECT_STYLE[sym]
        p[key + "Text"] = f"{sym or ' '} {name}"
        p[key + "Css"] = (f"background:{bg};color:{fg};border-radius:3px;padding-left:4px;"
                          "box-sizing:border-box;line-height:13px;font-weight:500")
    if kind == "intervention":
        # The sheet writes costs as filled and empty tokens (e.g. three yellow, one grey).
        # Only the filled ones are the cost; they become outlined slots that tokens fill.
        p["finNeed"] = clean(row["financial support"]).count("\U0001F7E1")
        p["polNeed"] = clean(row["political support"]).count("\U0001F7E9")
        for k in range(MAX_SLOTS):
            p[f"f{k}Css"] = ("border:2px dashed #c9a000;border-radius:50%;background:#fff8d6;box-sizing:border-box"
                             if k < p["finNeed"] else "display:none")
            p[f"p{k}Css"] = ("border:2px dashed #23893f;border-radius:3px;background:#e3f8e8;box-sizing:border-box"
                             if k < p["polNeed"] else "display:none")
    return p


def face_template(kind):
    head_bg = "#d40000" if kind == "crisis" else "#00a136"
    objs = [{
        "type": "text", "x": 5, "y": 5, "width": CARD_W - 10, "height": 34,
        "fontSize": 11, "textAlign": "left", "color": "white",
        "css": (f"background:{head_bg};border-radius:3px;padding:2px 4px;box-sizing:border-box;"
                "font-weight:bold;line-height:1.15;overflow:hidden"),
        "dynamicProperties": {"value": "title"},
    }]
    y = 43
    if kind == "intervention":
        for i, (prop, cap) in enumerate((("f", "Financial"), ("p", "Political"))):
            x0s = SLOT_X0[prop]
            objs.append({"type": "text", "x": x0s, "y": y, "width": 68, "height": 9,
                         "fontSize": 7, "textAlign": "left", "color": "black", "value": cap})
            for k in range(MAX_SLOTS):
                objs.append({"type": "text", "x": x0s + k * SLOT_STEP, "y": SLOT_Y, "width": SLOT_SIZE,
                             "height": SLOT_SIZE, "fontSize": 1, "value": "",
                             "dynamicProperties": {"css": f"{prop}{k}Css"}})
        y += 27
    for _, _, key in INDICATORS:
        objs.append({"type": "text", "x": 5, "y": y, "width": CARD_W - 10, "height": 13,
                     "fontSize": 8, "textAlign": "left", "color": "black",
                     "dynamicProperties": {"value": key + "Text", "css": key + "Css"}})
        y += 15
    objs.append({"type": "text", "x": 5, "y": y + 2, "width": CARD_W - 10, "height": CARD_H - y - 6,
                 "fontSize": 6.3, "textAlign": "left", "color": "black",
                 "css": "line-height:1.2;white-space:pre-line;overflow:hidden",
                 "dynamicProperties": {"value": "desc"}})
    if kind == "intervention":
        # Green frame shown once every slot is filled
        objs.append({"type": "text", "x": 0, "y": 0, "width": CARD_W, "height": CARD_H, "fontSize": 1,
                     "value": "", "dynamicProperties": {"css": "fundCss"}})
    return [{"objects": objs, "border": False, "radius": 8,
             "css": "background:#f6f6f6;border:2px solid black;box-sizing:border-box"}]


def token_layout_routine():
    """Runs on an intervention card: lines its tokens up in the slots and shows the green frame when full."""
    r = [{"func": "SELECT", "property": "parent", "value": "${PROPERTY id}", "collection": "kids"}]
    for kind, pre in (("fin", "f"), ("pol", "p")):
        r += [{"func": "SELECT", "source": "kids", "property": "tokenType", "value": kind, "collection": f"k{pre}"},
              {"func": "COUNT", "collection": f"k{pre}", "variable": f"n{pre}"},
              "var i = 0",
              {"func": "FOREACH", "collection": f"k{pre}", "loopRoutine": [
                  f"var px = ${{i}} * {SLOT_STEP}",
                  f"var px = ${{px}} + {SLOT_X0[pre] - 1}",
                  {"func": "SET", "collection": "DEFAULT", "property": "x", "value": "${px}"},
                  {"func": "SET", "collection": "DEFAULT", "property": "y", "value": SLOT_Y - 1},
                  "var i = ${i} + 1"]}]
    r += ["var a = ${nf} == ${PROPERTY finNeed}",
          "var b = ${np} == ${PROPERTY polNeed}",
          "var ok = ${a} && ${b}",
          {"func": "IF", "condition": "${ok}",
           "thenRoutine": [{"func": "SET", "collection": "thisButton", "property": "fundCss", "value": FUNDED_CSS}],
           "elseRoutine": [{"func": "SET", "collection": "thisButton", "property": "fundCss",
                            "value": NOT_FUNDED_CSS}]}]
    return r


def token_enter_routine():
    """A token dropped on a card: send it home if that kind of slot is already full, then tidy the slots."""
    return [
        {"func": "GET", "collection": "child", "property": "tokenType", "variable": "t"},
        {"func": "SELECT", "property": "parent", "value": "${PROPERTY id}", "collection": "kids"},
        {"func": "SELECT", "source": "kids", "property": "tokenType", "value": "${t}", "collection": "same"},
        {"func": "COUNT", "collection": "same", "variable": "n"},
        "var isFin = ${t} == 'fin'",
        {"func": "IF", "condition": "${isFin}",
         "thenRoutine": ["var need = ${PROPERTY finNeed}"],
         "elseRoutine": ["var need = ${PROPERTY polNeed}"]},
        "var over = ${n} > ${need}",
        {"func": "IF", "condition": "${over}", "thenRoutine": [
            {"func": "GET", "collection": "child", "property": "homeX", "variable": "hx"},
            {"func": "GET", "collection": "child", "property": "homeY", "variable": "hy"},
            {"func": "SET", "collection": "child", "property": "parent", "value": None},
            {"func": "SET", "collection": "child", "property": "x", "value": "${hx}"},
            {"func": "SET", "collection": "child", "property": "y", "value": "${hy}"}]},
        *token_layout_routine(),
    ]


def build_deck(kind, df, deck_id, deck_x, index_holders):
    df = df[df["FSA status"].isin(INCLUDE_STATUS)].reset_index(drop=True)
    prefix = "cr" if kind == "crisis" else "in"
    card_types = {}
    for _, row in df.iterrows():
        card_types[f"{prefix}{int(row['id']):03d}"] = card_type_props(row, kind)
    defaults = {"width": CARD_W, "height": CARD_H, "enlarge": 2.2}
    if kind == "intervention":
        defaults.update({
            "dropTarget": [{"tokenType": "fin"}, {"tokenType": "pol"}],
            "fundCss": NOT_FUNDED_CSS,
            "enterRoutine": token_enter_routine(),
            "leaveRoutine": token_layout_routine(),
        })
    add({"type": "deck", "id": deck_id, "x": deck_x, "y": 1100,
         "cardDefaults": defaults, "faceTemplates": face_template(kind), "cardTypes": card_types})

    # Lay the cards face up in the index holders, sorted by title
    names = sorted(card_types, key=lambda k: card_types[k]["title"].lower())
    per = math.ceil(len(names) / len(index_holders))
    for h, holder_id in enumerate(index_holders):
        chunk = names[h * per:(h + 1) * per]
        step = widgets[holder_id]["stackOffsetY"]
        for i, ct in enumerate(chunk):
            add({"type": "card", "id": f"{ct}", "deck": deck_id, "cardType": ct, "home": holder_id,
                 "parent": holder_id, "x": HOLDER_PAD, "y": HOLDER_PAD + i * step, "z": i + 1})
    return len(names), per


def index_holder(id, x, y, n_cards, step):
    return add({"type": "holder", "id": id, "x": x, "y": y,
                "width": CARD_W + 2 * HOLDER_PAD,
                "height": CARD_H + 2 * HOLDER_PAD + (n_cards - 1) * step,
                "stackOffsetY": step, "alignChildren": True, "dropTarget": {"type": "card"}})


# ---------------------------------------------------------------- layout

def build(lib: Path):
    crises = pd.read_csv(lib / "crises_FSA.csv")
    interventions = pd.read_csv(lib / "interventions_FSA.csv")
    scenarios = pd.read_csv(lib / "scenarios_FSA.csv")

    n_cr = int(crises["FSA status"].isin(INCLUDE_STATUS).sum())
    n_in = int(interventions["FSA status"].isin(INCLUDE_STATUS).sum())
    step = 17
    hw = CARD_W + 2 * HOLDER_PAD

    # Title
    label("title", 335, 2, 930, 38, html_=(
        f"<a href='{WEBSITE}' target='_blank' rel='noopener' "
        "style='color:black;text-decoration:none;cursor:pointer'>Barefood</a>"),
          css="font-size:26px;font-weight:bold;text-align:center;line-height:38px")

    # Crisis index (left)
    label("cr_head", 5, 8, 320, 40, html_=(
        "<div style='background:#ff5d5d;border:1px solid black;border-radius:6px;"
        "text-align:center;font-weight:bold;font-size:18px;line-height:38px'>Crises</div>"))
    per_cr = math.ceil(n_cr / 2)
    index_holder("cr_index_1", 5, 55, per_cr, step)
    index_holder("cr_index_2", 5 + hw + 4, 55, per_cr, step)
    build_deck("crisis", crises, "deck_crisis", 1700, ["cr_index_1", "cr_index_2"])

    # Intervention index (right)
    label("in_head", 1275, 8, 320, 40, html_=(
        "<div style='background:#5dff7b;border:1px solid black;border-radius:6px;"
        "text-align:center;font-weight:bold;font-size:18px;line-height:38px'>Interventions</div>"))
    per_in = math.ceil(n_in / 2)
    index_holder("in_index_1", 1275, 55, per_in, step)
    index_holder("in_index_2", 1275 + hw + 4, 55, per_in, step)
    build_deck("intervention", interventions, "deck_intervention", 1900, ["in_index_1", "in_index_2"])

    # Scenario: one shared panel, four buttons that switch it
    sx, sy, sw = 335, 44, 930
    # The panel's css also holds the animated flames used behind the After the Unrest scenario
    TAB_ON, TAB_OFF = "#efe7f3", "#cdbcd6"      # chosen tab matches the panel; the others are darker
    TAB_X0 = sx + 150                              # tabs start here, leaving room for the word Scenarios
    TAB_STEP = (sx + sw - 6 - TAB_X0) / len(scenarios)
    label("scen_heading", sx + 4, sy + 2, 140, 30, "Scenarios",
          "font-size:20px;font-weight:bold;line-height:30px")
    PANEL_LOOK = "background:#efe7f3;border:2px solid #333;border-radius:6px;overflow:hidden"
    label("scenario_panel", sx, sy + 32, sw, 214, html_=(
        "<div style='padding:8px;font-size:14px'>Choose a scenario above.</div>"),
        css={
            "inline": PANEL_LOOK,
            " .bf-burn": {"position": "absolute", "inset": "0", "pointer-events": "none", "overflow": "hidden"},
            " .bf-glow": {"position": "absolute", "left": "0", "right": "0", "bottom": "0", "height": "100%",
                          "background": "linear-gradient(to top, rgba(255,90,0,0.55) 0%, rgba(255,150,40,0.30) 30%, "
                                        "rgba(255,200,120,0.10) 60%, rgba(255,255,255,0) 85%)",
                          "animation": "bfPulse 3s ease-in-out infinite alternate"},
            " .bf-tongue": {"position": "absolute", "bottom": "-12px",
                            "border-radius": "50% 50% 30% 30% / 70% 70% 30% 30%",
                            "background": "radial-gradient(ellipse at 50% 90%, rgba(255,240,170,0.9) 0%, "
                                          "rgba(255,170,0,0.75) 30%, rgba(255,70,0,0.45) 60%, rgba(255,40,0,0) 75%)",
                            "filter": "blur(4px)", "transform-origin": "50% 100%", "opacity": "0.75",
                            "animation-name": "bfLick", "animation-iteration-count": "infinite",
                            "animation-direction": "alternate", "animation-timing-function": "ease-in-out"},
            " .bf-spark": {"position": "absolute", "bottom": "0", "width": "4px", "height": "4px",
                           "border-radius": "50%", "background": "#ffcf5a", "box-shadow": "0 0 6px #ff7a00",
                           "opacity": "0", "animation-name": "bfSpark", "animation-iteration-count": "infinite",
                           "animation-timing-function": "ease-out"},
            " .bf-content": {"position": "relative", "z-index": "1"},
            "@keyframes bfPulse": {"0%": {"opacity": "0.75"}, "100%": {"opacity": "1"}},
            "@keyframes bfLick": {"0%": {"transform": "scale(1, 1) skewX(-4deg)"},
                                  "100%": {"transform": "scale(1.1, 0.82) skewX(5deg)"}},
            "@keyframes bfSpark": {"0%": {"transform": "translateY(0)", "opacity": "0"},
                                   "20%": {"opacity": "1"},
                                   "100%": {"transform": "translateY(-170px) translateX(18px)", "opacity": "0"}},
        })
    import random as _random
    _r = _random.Random(11)
    burn = ("<div class='bf-burn'><div class='bf-glow'></div>"
            + "".join(f"<div class='bf-tongue' style='left:{round(-40 + k * 990 / 18 + _r.randint(-12, 12))}px;"
                      f"width:{_r.randint(70, 120)}px;height:{_r.randint(45, 85)}px;"
                      f"animation-duration:{_r.randint(500, 900)}ms;animation-delay:{_r.randint(0, 400)}ms'></div>"
                      for k in range(18))
            + "".join(f"<div class='bf-spark' style='left:{_r.randint(10, 920)}px;"
                      f"animation-duration:{_r.randint(2200, 3800)}ms;animation-delay:{_r.randint(0, 3000)}ms'></div>"
                      for _ in range(14))
            + "</div>")
    widgets["scenario_panel"]["enlarge"] = 1.6
    bw = sw / len(scenarios)
    for i, (_, row) in enumerate(scenarios.iterrows()):
        cols = []
        for j in range(1, 5):
            head = html.escape(clean(row[f"headline{j}"]))
            body = html.escape(clean(row[f"summary{j}"])).replace("\n\n", "<br>").replace("\n", " ")
            cols.append(f"<div><div style='font-weight:bold;font-size:13px;margin-bottom:3px'>{head}</div>"
                        f"<div style='font-size:10.2px;line-height:1.24'>{body}</div></div>")
        years = html.escape(period(row["years"]))
        is_unrest = "unrest" in clean(row["years"]).lower()
        if is_unrest:
            unrest_btn = f"scen_btn_{i}"
        panel = ((burn if is_unrest else "")
                 + "<div class='bf-content' style='padding:6px 8px'>"
                 "<div style='display:grid;grid-template-columns:repeat(4,1fr);gap:10px'>"
                 + "".join(cols) + "</div></div>")
        if is_unrest:
            # After the Unrest is played in the round after the one where unrest broke out
            set_round = ["var rr = ${PROPERTY round OF neg_table} + 1", "var rr = min ${rr} 3"]
        else:
            set_round = [f"var rr = {i + 1}"]
        set_round += [{"func": "SET", "collection": ["neg_table"], "property": "round", "value": "${rr}"},
                      {"func": "SET", "collection": ["neg_commit"], "property": "text",
                       "value": "Fund and add to Round ${rr}"}]
        # Folder-style tabs on top of the scenario panel. The chosen tab takes the panel's colour and
        # reaches one pixel down over the panel's top edge, so it looks joined to it.
        tab_ids = [f"scen_btn_{k}" for k in range(len(scenarios))]
        button(f"scen_btn_{i}", round(TAB_X0 + i * TAB_STEP), sy, round(TAB_STEP) - 6, 32, period(row["years"]),
               [{"func": "SET", "collection": tab_ids, "property": "tabBg", "value": TAB_OFF},
                {"func": "SET", "collection": tab_ids, "property": "tabWeight", "value": "normal"},
                {"func": "SET", "collection": tab_ids, "property": "tabShadow", "value": "none"},
                # tabs that aren't chosen stop just above the panel, so its top edge shows beneath them
                {"func": "SET", "collection": tab_ids, "property": "height", "value": 32},
                {"func": "SET", "collection": "thisButton", "property": "height", "value": 34},
                {"func": "SET", "collection": "thisButton", "property": "tabBg", "value": TAB_ON},
                {"func": "SET", "collection": "thisButton", "property": "tabWeight", "value": "bold"},
                # The chosen tab's sides stop exactly on the panel's top edge; a strip of panel colour
                # just below the tab hides that edge, so tab and panel share one outline.
                {"func": "SET", "collection": "thisButton", "property": "tabShadow",
                 "value": f"0 3px 0 0 {TAB_ON}"},
                {"func": "SET", "collection": ["scenario_panel"], "property": "html", "value": panel},
                *set_round],
               css=("background:${PROPERTY tabBg};color:black;font-size:13px;font-weight:${PROPERTY tabWeight};"
                    "border:2px solid #333;border-bottom:none;border-radius:9px 9px 0 0;"
                    "box-shadow:${PROPERTY tabShadow};outline:none;padding:0 6px"))
        widgets[f"scen_btn_{i}"].update({"tabBg": TAB_OFF, "tabWeight": "normal", "tabShadow": "none",
                                         "layer": 2})
        # Hover preview: while the pointer is over this tab, a copy of the panel showing this
        # scenario covers the real panel; it disappears again when the pointer moves away.
        flame_css = {k: v for k, v in widgets["scenario_panel"]["css"].items() if k != "inline"}
        add({"id": f"scen_preview_{i}", "x": sx, "y": sy + 32, "width": sw, "height": 214,
             "movable": False, "clickable": False, "layer": 1, "z": 9000,
             "html": panel + ("<div style='position:absolute;right:8px;bottom:6px;z-index:2;background:#333;"
                              "color:white;font-size:11px;font-weight:bold;padding:3px 8px;border-radius:10px'>"
                              f"Preview: {years}. Click the tab to choose it</div>"),
             "css": {"inline": "display:none;pointer-events:none;" + PANEL_LOOK,
                     f"#w_scen__btn__{i}:hover ~ ${{THIS}}": {"display": "block !important"},
                     **flame_css}})

    # Rounds
    # Each round is a yellow panel with its title at the top and its Crises and Interventions
    # boxes inside. The boxes are drawn 15% larger (scale), so the cards in them are easier to read.
    rx, ry, rw, rh = 335, 300, 310, 690
    RS = 1.15
    box_w, box_h = rw - 6 - 12, (rh - 34 - 3 * 6) / 2          # on-screen size of each box
    in_w, in_h = box_w / RS, box_h / RS                        # its size before scaling
    for r in range(3):
        x = rx + r * rw
        label(f"round_{r+1}_label", x, ry, rw - 6, rh, html_=(
            f"<div style='font-size:17px;font-weight:bold;text-align:center;line-height:30px'>"
            f"Round {r+1}: {html.escape(period(scenarios.iloc[r]['years']))}</div>"),
            css="background:#fff0cd;border:1px solid black;border-radius:8px", layer=-4)
        for k, (name, bg) in enumerate((("Crises", "#ffdede"), ("Interventions", "#deffe5"))):
            add({"type": "holder", "id": f"round_{r+1}_{name.lower()}",
                 "x": round(x + 6, 2), "y": round(ry + 34 + k * (box_h + 6), 2),
                 "width": round(in_w, 2), "height": round(in_h, 2), "scale": RS,
                 "css": "transform-origin:0 0", "text": name, "color": bg,
                 "stackOffsetX": round((in_w - 2 * HOLDER_PAD - CARD_W) / 3, 2), "alignChildren": True,
                 "dropTarget": {"type": "card"}})

    # Negotiating table: a wooden table that covers the rounds during the negotiation phase.
    # Teams drag intervention cards onto it and fill each card's slots with tokens.
    # "Fund" moves fully funded cards into the current round, sends the rest home and bins loose tokens.
    TX, TY, TW, TH = 335, 300, 925, 690
    HIDE = 3000                              # added to x while the table is put away
    table_ids = ["neg_table", "neg_commit", "neg_close", "neg_bin", "neg_hint"]
    add({"type": "holder", "id": "neg_table", "x": TX + HIDE, "y": TY, "width": TW, "height": TH,
         "layer": 1, "round": 1, "color": "transparent", "text": "",
         "dropTarget": {"type": "card"}, "alignChildren": True,
         "dropOffsetX": 22, "dropOffsetY": 70, "stackOffsetX": 150,
         "css": {
             "inline": ("background:"
                        "repeating-linear-gradient(92deg, rgba(255,255,255,0.05) 0 2px, rgba(0,0,0,0) 2px 11px),"
                        "repeating-linear-gradient(88deg, rgba(60,30,10,0.18) 0 1px, rgba(0,0,0,0) 1px 23px),"
                        "linear-gradient(180deg, #a8703f 0%, #8f5a2e 40%, #9c6334 70%, #7d4c25 100%);"
                        "border:12px solid #5a361a;border-radius:22px;box-sizing:border-box;"
                        "box-shadow:0 12px 30px rgba(0,0,0,0.45), inset 0 0 40px rgba(40,20,5,0.55)"),
             "::before": {"content": "'Negotiating table'", "position": "absolute", "left": "0", "right": "0",
                          "top": "10px", "text-align": "center", "font": "bold 34px Georgia, serif",
                          "color": "#fbecd0", "letter-spacing": "1px",
                          "text-shadow": "0 2px 0 #4a2a10, 0 0 12px rgba(0,0,0,0.5)"},
         }})
    label("neg_hint", TX + 24 + HIDE, TY + 322, 560, 60, html_=(
        "<div style='color:#fbecd0;font-size:14px;line-height:1.45'>"
        "<b>Drag intervention cards onto the table.</b><br>"
        "Drop tokens on a card to fill its slots. A card turns green when it is fully funded.<br>"
        "Tokens left loose on the table go in the bin when you press Fund.</div>"),
        css="background:transparent", layer=2)
    add({"id": "neg_bin", "x": TX + TW - 130 + HIDE, "y": TY + TH - 150, "width": 100, "height": 120,
         "movable": False, "layer": 2,
         "html": ("<div style='position:absolute;left:8px;right:8px;top:6px;height:12px;background:#4b5058;"
                  "border-radius:6px 6px 2px 2px'></div>"
                  "<div style='position:absolute;left:38px;right:38px;top:0;height:8px;background:#4b5058;"
                  "border-radius:4px 4px 0 0'></div>"
                  "<div style='position:absolute;left:14px;right:14px;top:20px;bottom:0;"
                  "background:repeating-linear-gradient(90deg,#6b717b 0 6px,#5a6069 6px 14px);"
                  "border-radius:0 0 10px 10px'></div>"
                  "<div style='position:absolute;left:0;right:0;bottom:-20px;text-align:center;color:#fbecd0;"
                  "font-size:12px'>Bin</div>"),
         "css": "background:transparent;overflow:visible"})
    BIN_X, BIN_Y = TX + TW - 130 + 41, TY + TH - 150 + 60

    # Commit: fund cards, return the rest, bin loose tokens, put the table away
    fund = [
        {"func": "SELECT", "property": "parent", "value": "neg_table", "collection": "tableCards"},
        "var rnd = ${PROPERTY round OF neg_table}",
        {"func": "FOREACH", "collection": "tableCards", "loopRoutine": [
            "var cid = ${widgetID}",
            {"func": "SELECT", "property": "parent", "value": "${cid}", "collection": "kids"},
            {"func": "SELECT", "source": "kids", "property": "tokenType", "value": "fin", "collection": "kf"},
            {"func": "COUNT", "collection": "kf", "variable": "nf"},
            {"func": "SELECT", "source": "kids", "property": "tokenType", "value": "pol", "collection": "kp"},
            {"func": "COUNT", "collection": "kp", "variable": "np"},
            "var fneed = ${PROPERTY finNeed OF $cid}",
            "var pneed = ${PROPERTY polNeed OF $cid}",
            "var a = ${nf} == ${fneed}",
            "var b = ${np} == ${pneed}",
            "var ok = ${a} && ${b}",
            {"func": "IF", "condition": "${ok}",
             "thenRoutine": [
                 # spent tokens stay locked in the card's slots as a record of the deal;
                 # the card goes into this round's Interventions box
                 {"func": "SET", "collection": "kids", "property": "movable", "value": False},
                 {"func": "MOVE", "collection": "DEFAULT", "to": "round_${rnd}_interventions"}],
             "elseRoutine": [
                 # not fully funded: tokens fly back to their team, the card goes back to the stack
                 {"func": "SET", "collection": "kids", "property": "fly", "value": "transform 0.7s ease-in-out"},
                 {"func": "FOREACH", "collection": "kids", "loopRoutine": [
                     "var hx = ${PROPERTY homeX OF $widgetID}",
                     "var hy = ${PROPERTY homeY OF $widgetID}",
                     {"func": "SET", "collection": "DEFAULT", "property": "parent", "value": None},
                     {"func": "SET", "collection": "DEFAULT", "property": "x", "value": "${hx}"},
                     {"func": "SET", "collection": "DEFAULT", "property": "y", "value": "${hy}"}]},
                 "var home = ${PROPERTY home OF $cid}",
                 {"func": "MOVE", "collection": "DEFAULT", "to": "${home}"}]},
        ]},
        # loose tokens lying on the table go into the bin
        {"func": "SELECT", "property": "tokenType", "value": "fin", "collection": "tk"},
        {"func": "SELECT", "property": "tokenType", "value": "pol", "collection": "tk", "mode": "add"},
        {"func": "SELECT", "source": "tk", "property": "parent", "value": None, "collection": "loose"},
        {"func": "SELECT", "source": "loose", "property": "x", "relation": ">=", "value": TX, "collection": "loose"},
        {"func": "SELECT", "source": "loose", "property": "x", "relation": "<=", "value": TX + TW, "collection": "loose"},
        {"func": "SELECT", "source": "loose", "property": "y", "relation": ">=", "value": TY, "collection": "loose"},
        {"func": "SET", "collection": "loose", "property": "fly",
         "value": "transform 0.8s cubic-bezier(.5,-0.3,.9,.6), opacity 0.4s ease-in 0.7s"},
        {"func": "SET", "collection": "loose", "property": "x", "value": BIN_X},
        {"func": "SET", "collection": "loose", "property": "y", "value": BIN_Y},
        {"func": "SET", "collection": "loose", "property": "fade", "value": 0},
        {"func": "DELAY", "milliseconds": 1300},
        {"func": "SET", "collection": "loose", "property": "fly", "value": "none"},
        {"func": "SET", "collection": "loose", "property": "x", "value": OFF_X},
        {"func": "SET", "collection": "tk", "property": "fly", "value": "none"},
        # put the table away
        *[{"func": "SET", "collection": [i], "property": "x", "value": widgets[i]["x"]} for i in
          ("neg_table", "neg_hint", "neg_bin")],
        {"func": "SET", "collection": ["neg_commit"], "property": "x", "value": TX + TW - 330 + HIDE},
        {"func": "SET", "collection": ["neg_close"], "property": "x", "value": TX + 24 + HIDE},
    ]
    button("neg_commit", TX + TW - 330 + HIDE, TY + TH - 72, 180, 46, "Fund and add to Round 1", fund,
           css="font-size:15px;font-weight:bold;background:#1f8a3c;border-color:#0f5a22")
    widgets["neg_commit"]["layer"] = 2
    close = [*[{"func": "SET", "collection": [i], "property": "x", "value": widgets[i]["x"]} for i in
               ("neg_table", "neg_hint", "neg_bin")],
             {"func": "SET", "collection": ["neg_commit"], "property": "x", "value": TX + TW - 330 + HIDE},
             {"func": "SET", "collection": ["neg_close"], "property": "x", "value": TX + 24 + HIDE}]
    button("neg_close", TX + 24 + HIDE, TY + TH - 72, 200, 46, "Close table (keep cards)", close,
           css="font-size:13px;background:#6b4423;border-color:#3e2410")
    widgets["neg_close"]["layer"] = 2
    open_table = [{"func": "SET", "collection": [i], "property": "x", "value": widgets[i]["x"] - HIDE}
                  for i in table_ids]
    button("neg_open", 5, 944, 320, 46, "Negotiation phase",
           open_table, css="font-size:16px;font-weight:bold;background:#8f5a2e;border-color:#5a361a")

    # Stakeholders and tokens (bottom left)
    top = 55 + CARD_H + 2 * HOLDER_PAD + (per_cr - 1) * step + 12
    box_h = (936 - top) / len(STAKEHOLDERS)          # leaves room for the Negotiation phase button below
    for i, (name, (fin, pol)) in enumerate(STAKEHOLDERS.items()):
        y = round(top + i * box_h)
        sid = "sh_" + "".join(c for c in name.lower() if c.isalnum())
        label(sid, 5, y, 320, round(box_h) - 4, "",
              f"background:{STAKEHOLDER_COLOURS.get(name, '#ffffff')};border:2px solid #999;"
              "border-radius:5px;font-size:12px;font-weight:bold;padding:3px 6px;box-sizing:border-box",
              layer=-2)
        hover_label(f"{sid}_name", 11, y + 5, 180, 34, name, STAKEHOLDER_INFO[name],
                    {"left": "190px", "top": "0"} if i < 4 else {"left": "190px", "bottom": "0"},
                    "font-size:15px;font-weight:bold;line-height:18px")
        for t in range(fin):
            token(f"{sid}_fin_{t}", "fin", 195 + t * 22, y + 6, 500 + t)
        for t in range(pol):
            token(f"{sid}_pol_{t}", "pol", 195 + t * 22, y + 27, 500 + t)

    # Scales and civil unrest (bottom right), drawn like the mural:
    # a red-to-green bar per scale with a draggable white marker (13 positions, 0 to 12),
    # and a row of boxes 12 to 2 with a red ring marking the civil unrest threshold.
    top_in = 55 + CARD_H + 2 * HOLDER_PAD + (per_in - 1) * step + 12
    x0 = 1275
    label("scales_head", x0, top_in, 320, 30, html_=(
        "<div style='background:linear-gradient(90deg,#f4a09a,#e8d9a8,#b9dca0);border:1px solid black;"
        "border-radius:6px;text-align:center;font-weight:bold;font-size:17px;line-height:28px'>Scales</div>"))

    bar_x, bar_w, bar_h = x0 + 8, 304, 22
    mk = 22                                   # marker diameter
    slot = (bar_w - 8 - mk) / 12              # distance between the 13 marker positions
    mk_x0 = bar_x + 4                         # marker x at score 0
    calc = ["// Civil unrest threshold, as in the Streamlit app: 12 - int(average * 10 / 12)"]
    reset = []
    y = top_in + 36
    for _, name, key in INDICATORS:
        hover_label(f"lbl_{key}", x0 + 4, y, 312, 18, name, SCALE_INFO[key], {"left": "0", "bottom": "22px"},
                    "font-size:13px;font-weight:bold;line-height:18px")
        by = y + 19
        label(f"bar_{key}", bar_x, by, bar_w, bar_h, html_=(
            "<div style='position:relative;height:100%'>"
            "<div style='position:absolute;left:8px;right:8px;top:50%;border-top:1px dashed #333'></div>"
            "<div style='position:absolute;left:2px;top:-1px;font-size:13px;color:#333'>&#8592;</div>"
            "<div style='position:absolute;right:2px;top:-1px;font-size:13px;color:#333'>&#8594;</div>"
            "<div style='position:absolute;left:50%;top:3px;bottom:3px;border-left:1.5px solid #333'></div>"
            "</div>"),
            css="background:linear-gradient(90deg,#ee7b62,#d9a56a,#8fbf5a);border:1px solid #333;box-sizing:border-box",
            layer=-1)
        mid = round(mk_x0 + 6 * slot, 2)
        add({"id": f"mark_{key}", "x": mid, "y": by, "width": mk, "height": mk, "z": 600,
             "css": "border-radius:50%;background:white;border:1.5px solid #222;box-sizing:border-box",
             "grid": [{"x": slot, "y": 1000, "offsetX": mk_x0, "offsetY": by}],
             "dragLimit": {"minX": mk_x0, "maxX": round(mk_x0 + 12 * slot, 2), "minY": by, "maxY": by},
             "xChangeRoutine": [{"func": "CLICK", "collection": ["calc_unrest"]}]})
        calc += [f"var {key} = ${{PROPERTY x OF mark_{key}}} - {mk_x0}",
                 f"var {key} = ${{{key}}} / {slot}",
                 f"var {key} = round ${{{key}}}"]
        reset.append({"func": "SET", "collection": [f"mark_{key}"], "property": "x", "value": mid})
        y += 46

    # Civil unrest row: boxes 12 (red, left) to 2 (green, right)
    hover_label("unrest_lbl", x0 + 4, y + 2, 312, 18, "Civil unrest in the UK?", SCALE_INFO["unrest"],
                {"left": "0", "bottom": "22px"}, "font-size:13px;font-weight:bold;line-height:18px")
    box_w, box_h = 28, 24
    bx0 = x0 + (320 - 11 * box_w) / 2
    ry = y + 22
    for i, n in enumerate(range(12, 1, -1)):
        hue = round(120 * i / 10)
        label(f"unrest_box_{n}", round(bx0 + i * box_w, 2), ry, box_w, box_h, str(n),
              f"background:hsl({hue},65%,62%);border:1px solid #fff;box-sizing:border-box;color:white;"
              "font-weight:bold;font-size:13px;text-align:center;line-height:22px", layer=-1)
    ring = 30
    ring_x0 = round(bx0 + (box_w - ring) / 2, 2)
    ring_y = ry + (box_h - ring) / 2
    add({"id": "unrest_ring", "x": round(ring_x0 + 5 * box_w, 2), "y": ring_y, "width": ring, "height": ring, "z": 650,
         "css": "border-radius:50%;border:3px solid #c40000;background:transparent;box-sizing:border-box",
         "grid": [{"x": box_w, "y": 1000, "offsetX": ring_x0, "offsetY": ring_y}],
         "dragLimit": {"minX": ring_x0, "maxX": round(ring_x0 + 10 * box_w, 2), "minY": ring_y, "maxY": ring_y}})
    calc += ["var s = ${aff} + ${ava}", "var s = ${s} + ${suf}", "var s = ${s} + ${res}",
             "var s = ${s} + ${tru}", "var t = ${s} / 6", "var t = floor ${t}", "var thr = 12 - ${t}",
             "// box index: 12 is the first box, 2 the last",
             "var i = 12 - ${thr}", f"var rx = ${{i}} * {box_w}", f"var rx = ${{rx}} + {ring_x0}",
             {"func": "SET", "collection": ["unrest_ring"], "property": "x", "value": "${rx}"}]

    # Fire that sweeps up over the whole board when civil unrest is triggered
    import random
    rnd = random.Random(7)
    flames = []
    for i in range(30):
        w = rnd.randint(140, 260)
        left = round(-80 + i * 1700 / 30 + rnd.randint(-25, 25))
        h = rnd.randint(55, 95)
        flames.append(
            f"<div class='bf-flame' style='left:{left}px;width:{w}px;height:{h}%;"
            f"animation-delay:{rnd.randint(0, 300)}ms;animation-duration:{rnd.randint(260, 520)}ms'></div>")
    embers = []
    for i in range(40):
        embers.append(
            f"<div class='bf-ember' style='left:{rnd.randint(0, 1600)}px;"
            f"animation-delay:{rnd.randint(300, 2200)}ms;animation-duration:{rnd.randint(1200, 2200)}ms'></div>")
    fire_html = ("<div class='bf-fire'><div class='bf-wall'></div>" + "".join(flames) + "".join(embers) +
                 "</div><div class='bf-msg'>Civil unrest</div>")
    add({"id": "fire_overlay", "x": 2200, "y": 0, "width": 1600, "height": 1000, "z": 99999, "layer": 10,
         "movable": False, "clickable": False, "html": "",
         "css": {
             "inline": "pointer-events:none;background:transparent;overflow:hidden",
             " .bf-fire": {"position": "absolute", "inset": "0", "animation": "bfRise 4s ease-in-out forwards"},
             " .bf-wall": {"position": "absolute", "left": "0", "right": "0", "bottom": "0", "height": "100%",
                           "background": "linear-gradient(to top, #ffe9a0 0%, #ffb000 18%, #ff5a00 45%, "
                                         "rgba(200,20,0,0.85) 70%, rgba(80,0,0,0) 100%)"},
             " .bf-flame": {"position": "absolute", "bottom": "60%", "border-radius": "50% 50% 30% 30% / 70% 70% 30% 30%",
                            "background": "radial-gradient(ellipse at 50% 85%, #fff5b8 0%, #ffc000 25%, "
                                          "#ff5000 55%, rgba(255,40,0,0) 72%)",
                            "filter": "blur(6px)", "mix-blend-mode": "screen", "transform-origin": "50% 100%",
                            "animation-name": "bfFlicker", "animation-iteration-count": "infinite",
                            "animation-direction": "alternate", "animation-timing-function": "ease-in-out"},
             " .bf-ember": {"position": "absolute", "bottom": "40%", "width": "6px", "height": "6px",
                            "border-radius": "50%", "background": "#ffd36b", "box-shadow": "0 0 8px #ff8a00",
                            "opacity": "0", "animation-name": "bfEmber", "animation-iteration-count": "1",
                            "animation-fill-mode": "forwards"},
             " .bf-msg": {"position": "absolute", "left": "0", "right": "0", "top": "42%", "text-align": "center",
                          "font-size": "90px", "font-weight": "bold", "color": "white",
                          "text-shadow": "0 0 20px #000, 0 0 40px #7a0000", "opacity": "0",
                          "animation": "bfMsg 4s ease-in-out forwards"},
             "@keyframes bfRise": {"0%": {"transform": "translateY(100%)", "opacity": "1"},
                                   "30%": {"transform": "translateY(0%)", "opacity": "1"},
                                   "72%": {"transform": "translateY(0%)", "opacity": "1"},
                                   "100%": {"transform": "translateY(-8%)", "opacity": "0"}},
             "@keyframes bfFlicker": {"0%": {"transform": "scale(1, 1) skewX(-3deg)"},
                                      "100%": {"transform": "scale(1.12, 0.88) skewX(4deg)"}},
             "@keyframes bfEmber": {"0%": {"transform": "translateY(0)", "opacity": "0"},
                                    "15%": {"opacity": "1"},
                                    "100%": {"transform": "translateY(-500px) translateX(40px)", "opacity": "0"}},
             "@keyframes bfMsg": {"0%": {"opacity": "0", "transform": "scale(0.8)"},
                                  "30%": {"opacity": "1", "transform": "scale(1)"},
                                  "72%": {"opacity": "1", "transform": "scale(1)"},
                                  "100%": {"opacity": "0", "transform": "scale(1.05)"}},
         }})
    fire_show = [
        {"func": "SET", "collection": ["fire_overlay"], "property": "x", "value": 0},
        {"func": "SET", "collection": ["fire_overlay"], "property": "html", "value": fire_html},
        {"func": "DELAY", "milliseconds": 4100},
        {"func": "SET", "collection": ["fire_overlay"], "property": "html", "value": ""},
        {"func": "SET", "collection": ["fire_overlay"], "property": "x", "value": 2200},
    ]

    y = ry + box_h + 10
    add({"type": "dice", "id": "die1", "x": x0 + 4, "y": y, "width": 40, "height": 40, "activeFace": 2})
    add({"type": "dice", "id": "die2", "x": x0 + 50, "y": y, "width": 40, "height": 40, "activeFace": 3})
    button("roll", x0 + 100, y + 2, 90, 36, "Roll!", [
        {"func": "CLICK", "collection": ["die1", "die2"]},
        "var d1 = ${PROPERTY value OF die1}",
        "var d2 = ${PROPERTY value OF die2}",
        "var r = ${d1} + ${d2}",
        "// The threshold is wherever the red ring sits, so a facilitator's override counts",
        f"var i = ${{PROPERTY x OF unrest_ring}} - {ring_x0}",
        f"var i = ${{i}} / {box_w}",
        "var i = round ${i}",
        "var thr = 12 - ${i}",
        "var hit = ${thr} > ${r}",
        {"func": "IF", "condition": "${hit}",
         "thenRoutine": [{"func": "SET", "collection": ["roll_result"], "property": "html",
                          "value": "<div style='background:#ff8080;padding:3px 6px;border-radius:4px'>"
                                   "<b>Rolled ${r} against ${thr}: civil unrest is triggered and we play the After the Unrest scenario</b></div>"},
                         {"func": "CLICK", "collection": [unrest_btn]},
                         *fire_show],
         "elseRoutine": [{"func": "SET", "collection": ["roll_result"], "property": "html",
                          "value": "<div style='background:#a8f0c4;padding:3px 6px;border-radius:4px'>"
                                   "<b>Rolled ${r} against ${thr}: no civil unrest</b></div>"}]},
    ], css="font-size:16px;font-weight:bold")
    button("reset_scales", x0 + 198, y + 2, 118, 36, "Reset scales", [
        *reset,
        {"func": "CLICK", "collection": ["calc_unrest"]},
        {"func": "SET", "collection": ["roll_result"], "property": "html",
         "value": "Roll two dice. If the roll is lower than the ring, civil unrest is triggered and we play the After the Unrest scenario."},
    ], css="font-size:12px")
    label("roll_result", x0 + 4, y + 46, 312, 40,
          html_="Roll two dice. If the roll is lower than the ring, civil unrest is triggered and we play the After the Unrest scenario.",
          css="font-size:11px;line-height:1.3")
    # Hidden helper that recalculates the threshold; the markers click it when they move
    button("calc_unrest", 2100, 0, 60, 30, "calc", calc)

    return n_cr, n_in


def main():
    here = Path(__file__).resolve().parent
    lib = Path(sys.argv[1]) if len(sys.argv) > 1 else here.parent / "library"
    out = Path(sys.argv[2]) if len(sys.argv) > 2 else here
    out.mkdir(parents=True, exist_ok=True)
    n_cr, n_in = build(lib)
    state = {"_meta": {
        "version": 21,
        "gameSettings": {"legacyModes": {"convertNumericVarParametersToNumbers": True,
                                         "useOneAsDefaultForVarParameters": True}},
        "info": {"name": "Barefood", "image": "", "rules": "", "bgg": "", "year": "2026",
                 "mode": "Cooperative", "time": "", "attribution": "", "showName": True,
                 "lastUpdate": 0, "skill": "", "description": "Barefood food system game board",
                 "similarImage": "", "similarName": "", "similarAwards": "", "ruleText": "",
                 "helpText": "", "similarDesigner": "", "variantImage": "",
                 "variant": f"Prototype ({', '.join(sorted(INCLUDE_STATUS))} cards)",
                 "language": "en-US", "players": "1-20"}}}
    state.update(widgets)
    with zipfile.ZipFile(out / "barefood.vtt", "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("0.json", json.dumps(state, ensure_ascii=False))
    print(f"{n_cr} crisis cards, {n_in} intervention cards, {len(widgets)} widgets -> {out}")


if __name__ == "__main__":
    main()
