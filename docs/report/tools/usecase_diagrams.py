"""Writes the use-case diagrams (figures/uc-*.tex) and the traceability table
(chapters/ch4-traceability.tex) from one list, so that every functional requirement has
exactly one use case with the same number (FR45.3 -> UC45.3) and every use case names the
tables of the ERD it reads or writes.

Usage: python3 -I tools/usecase_diagrams.py
The script also checks each diagram: no two lines may cross and no line may pass through a
use case or an actor. It stops without writing anything if a check fails.
"""
import math
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Use cases: id -> (name, ERD tables).  The id is the FR number with UC in front.
UC = {
 # Platform base
 "1": ("Request Company Workspace", "companies, users"),
 "2": ("Hold Request as Pending", "companies"),
 "3": ("View Company Requests", "companies, users, platform\\_admins"),
 "4": ("Approve or Reject Company", "companies, platform\\_admins"),
 "5": ("Suspend or Reactivate Company", "companies, platform\\_admins"),
 "6": ("Open Own Company Workspace", "all company tables (company\\_id)"),
 "7": ("Sign In", "users, companies"),
 "8": ("Refuse Invalid Sign-In", "users, companies"),
 "9": ("Check Password Policy", "users"),
 "10": ("Suggest Strong Password", "--"),
 "11": ("Lock Account After Failures", "users"),
 "12": ("Renew Session Automatically", "users"),
 "13": ("Change Own Password", "users"),
 "14": ("See Modules for Own Role", "users"),
 "15": ("Add Team Member", "users"),
 "16": ("Reset Member Password", "users"),
 "17": ("Change Role or Deactivate Member", "users"),
 "18": ("Edit Company Profile", "companies"),
 "19": ("View Dashboard", "bookings, inventory\\_items, attendance\\_logs"),
 # Module 1
 "20": ("Manage Clients", "clients"),
 "21": ("Create or Edit Booking", "bookings, clients, booking\\_history"),
 "22": ("Read Client Message with AI", "bookings"),
 "23": ("Fill Booking Form from Message", "bookings"),
 "24": ("Change Booking Status", "bookings, booking\\_history"),
 "25": ("Warn About Venue Clash", "bookings"),
 "26": ("Search and Filter Bookings", "bookings, clients"),
 "27": ("View Live Event Board", "bookings"),
 "28": ("Update Event Progress", "bookings, booking\\_history"),
 # Module 2
 "29": ("Manage Inventory Items", "inventory\\_items"),
 "30": ("Print QR Labels", "inventory\\_items"),
 "31": ("Send Out Items by QR", "item\\_movements, inventory\\_items, bookings"),
 "32": ("Record Returned Items", "item\\_movements, inventory\\_items"),
 "33": ("Reconcile Event Equipment", "item\\_movements, bookings"),
 "34": ("Alert Low or Missing Stock", "inventory\\_items, item\\_movements"),
 "35": ("Predict Equipment Needs", "bookings, item\\_movements, inventory\\_items"),
 # Module 3
 "36": ("Manage Staff Profiles", "staff\\_members"),
 "37": ("Register Staff Face", "face\\_embeddings, staff\\_members"),
 "38": ("Check In or Out by Face", "attendance\\_logs, face\\_embeddings"),
 "39": ("Check Liveness", "attendance\\_logs"),
 "40": ("Mark Attendance Manually", "attendance\\_logs"),
 "41": ("View Daily Attendance Sheet", "attendance\\_logs, staff\\_members"),
 "42": ("Export Days and Wages", "attendance\\_logs, staff\\_members"),
 "43": ("Delete Face Data", "face\\_embeddings"),
 # Module 4
 "44.1": ("Connect WhatsApp Number", "concierge\\_settings"),
 "44.2": ("Receive Client Message", "conversation\\_messages, concierge\\_settings"),
 "44.3": ("Keep One Chat per Number", "conversations, clients"),
 "44.4": ("Detect Message Language", "conversation\\_messages"),
 "44.5": ("Classify Message Intent", "conversation\\_messages"),
 "44.6": ("Manage Knowledge Base", "kb\\_entries, kb\\_passages"),
 "44.7": ("Answer from Knowledge Base", "kb\\_passages, conversation\\_messages"),
 "44.8": ("Collect Event Details", "conversations"),
 "44.9": ("Summarise Without Confirming", "conversations"),
 "44.10": ("Hand Off to Staff", "conversations"),
 "44.11": ("View Concierge Inbox", "conversations, conversation\\_messages"),
 "44.12": ("Reply, Hand Back or Close Chat", "conversation\\_messages, conversations"),
 "44.13": ("Turn Chat into Booking", "bookings, conversations, clients"),
 "44.14": ("Try the Chat Simulator", "conversations, conversation\\_messages"),
 "44.15": ("Stop Automatic Replies", "conversations, concierge\\_settings"),
 "44.16": ("Delete Conversation", "conversations, conversation\\_messages"),
 # Module 5
 "45.1": ("Record Ledger Entry", "ledger\\_entries"),
 "45.2": ("Choose Entry Type", "ledger\\_entries"),
 "45.3": ("Name the Party", "ledger\\_entries, clients, staff\\_members"),
 "45.4": ("Link Entry to Event", "ledger\\_entries, bookings"),
 "45.5": ("Check Amount and Currency", "ledger\\_entries, finance\\_settings"),
 "45.6": ("Void Entry with Reason", "ledger\\_entries, ledger\\_history"),
 "45.7": ("Keep Entry History", "ledger\\_history"),
 "45.8": ("Submit Expense Claim", "ledger\\_entries, ledger\\_receipts"),
 "45.9": ("Approve or Reject Claim", "ledger\\_entries, ledger\\_history"),
 "45.10": ("Track Own Claims", "ledger\\_entries"),
 "45.11": ("Read Receipt Photo", "ledger\\_receipts"),
 "45.12": ("Check Suggested Values", "ledger\\_entries"),
 "45.13": ("Store Receipt Without EXIF", "ledger\\_receipts"),
 "45.14": ("Enter Amounts by Hand", "ledger\\_entries"),
 "45.15": ("Score Entry for Anomalies", "ledger\\_entries"),
 "45.16": ("Flag Unusual or Duplicate Entry", "ledger\\_entries"),
 "45.17": ("Review Flagged Entry", "ledger\\_entries, ledger\\_history"),
 "45.18": ("Compare Amounts Across Currencies", "ledger\\_entries, finance\\_settings"),
 "45.19": ("View Booking Balances", "bookings, ledger\\_entries, item\\_movements"),
 "45.20": ("Prepare Payment Reminder", "bookings, clients"),
 "45.21": ("View Event Statement", "ledger\\_entries, bookings"),
 "45.22": ("View Totals for a Period", "ledger\\_entries"),
 "45.23": ("Work Out Wages Due", "attendance\\_logs, staff\\_members, ledger\\_entries"),
 "45.24": ("Export Ledger", "ledger\\_entries"),
 "45.25": ("Record Bank or Wallet Details", "ledger\\_entries"),
 # Module 6
 "46.1": ("Register Vehicles", "fleet\\_vehicles"),
 "46.2": ("Save Places", "fleet\\_places"),
 "46.3": ("Create Trip with Stops", "fleet\\_trips, fleet\\_stops"),
 "46.4": ("Work Out Planned Arrivals", "fleet\\_stops"),
 "46.5": ("See Next Destination", "fleet\\_trips, fleet\\_stops"),
 "46.6": ("Start Trip and Mark Stops", "fleet\\_trips, fleet\\_stops"),
 "46.7": ("Mark Arrival Automatically", "fleet\\_stops, fleet\\_positions"),
 "46.8": ("Cancel Trip", "fleet\\_trips"),
 "46.9": ("Share Phone Location", "fleet\\_positions"),
 "46.10": ("Send Tracker Position", "fleet\\_positions, fleet\\_vehicles"),
 "46.11": ("Accept Only Valid Positions", "fleet\\_positions"),
 "46.12": ("Watch Live Fleet Map", "fleet\\_positions, fleet\\_trips"),
 "46.13": ("Replay a Trip", "fleet\\_positions, fleet\\_stops"),
 "46.14": ("Estimate Arrival Times", "fleet\\_stops, fleet\\_positions"),
 "46.15": ("Raise Fleet Alerts", "fleet\\_trips, fleet\\_stops"),
 "46.16": ("Propose Day's Routes", "fleet\\_trips, fleet\\_stops, fleet\\_vehicles"),
 "46.17": ("Limit Driver to Own Trips", "fleet\\_trips"),
 # Modules 7-12 (FYP-II)
 "47": ("Quote and Suggest Menus", "to be designed in FYP-II"),
 "48": ("Allocate Shared Resources", "to be designed in FYP-II"),
 "49": ("Forecast Kitchen Needs", "to be designed in FYP-II"),
 "50": ("Design Venue Decoration", "to be designed in FYP-II"),
 "51": ("Follow Up with Clients", "to be designed in FYP-II"),
 "52": ("View Owner Reports", "to be designed in FYP-II"),
}

ACTOR = {"NO": "New company\\\\owner", "PA": "Platform\\\\administrator", "CU": "Company\\\\user", "OW": "Owner",
         "MG": "Manager", "ST": "Staff", "DR": "Driver", "AC": "Accounts", "CL": "Client",
         "WA": "WhatsApp\\\\Cloud API", "GT": "GPS tracker"}
ACTOR_PLAIN = {k: v.replace("\\\\", " ") for k, v in ACTOR.items()}

# Each diagram: rows of (actors, tree).  A tree is (uc, [(relation, subtree), ...]).
# Relations: "inc" = the parent includes the child, "ext" = the child extends the parent,
# "gen" = the child is a special kind of the parent.
def t(uc, *kids):
    return (uc, list(kids))


D = {
 "base": dict(
  caption="Use-Case Diagram of the Platform Base (UC1--UC19)",
  rows=[
   (["NO"], t("1", ("inc", t("2")))),
   (["PA"], t("3")), (["PA"], t("4")), (["PA"], t("5")),
   (["CU"], t("7", ("inc", t("6")), ("ext", t("8")), ("ext", t("11")))),
   (["CU"], t("12")), (["CU"], t("14")), (["CU"], t("19")),
   (["CU"], t("13", ("inc", t("9", ("ext", t("10"))))) ),
   (["MG"], t("15")), (["MG"], t("16")),
   (["OW"], t("17")), (["OW"], t("18")),
  ],
  extra=[("inc", "15", "9")],
  actor_gen=[("OW", "MG"), ("MG", "CU"), ("ST", "CU"), ("DR", "CU"), ("AC", "CU")],
 ),
 "m1": dict(
  caption="Use-Case Diagram of Module 1, Event Booking Engine (UC20--UC28)",
  rows=[
   (["MG"], t("20")),
   (["MG"], t("21", ("inc", t("25")), ("ext", t("22", ("inc", t("23")))))),
   (["MG"], t("26")), (["MG"], t("27")),
   (["MG"], t("24")),
   (["ST"], t("28")),
  ],
  extra=[("inc", "28", "24")],
  actor_gen=[],
 ),
 "m2": dict(
  caption="Use-Case Diagram of Module 2, QR Inventory and Custody (UC29--UC35)",
  rows=[
   (["MG"], t("29", ("ext", t("30")))),
   (["MG"], t("35")),
   (["MG"], t("33")),
   (["ST"], t("31", ("ext", t("34")))),
   (["ST"], t("32")),
  ],
  extra=[("ext", "32", "34")],
  actor_gen=[],
 ),
 "m3": dict(
  caption="Use-Case Diagram of Module 3, Face-Recognition Attendance (UC36--UC43)",
  rows=[
   (["MG"], t("36", ("ext", t("43")))),
   (["MG"], t("37")),
   (["MG"], t("40")),
   (["MG"], t("41")),
   (["AC"], t("42")),
   (["ST"], t("38", ("inc", t("39")))),
  ],
  extra=[],
  actor_gen=[],
 ),
 "m4": dict(
  caption="Use-Case Diagram of Module 4, WhatsApp Event Concierge (UC44.1--UC44.16)",
  rows=[
   (["OW"], t("44.1")), (["OW"], t("44.16")),
   (["MG"], t("44.6")), (["MG"], t("44.13")),
   (["ST"], t("44.11")), (["ST"], t("44.12")), (["ST"], t("44.14")),
   (["CL", "WA"], t("44.2", ("inc", t("44.3")), ("inc", t("44.4")), ("inc", t("44.5")),
                    ("ext", t("44.7")), ("ext", t("44.8", ("inc", t("44.9")))),
                    ("ext", t("44.10")), ("ext", t("44.15")))),
  ],
  extra=[],
  actor_gen=[("OW", "MG"), ("MG", "ST")],
 ),
 "m5": dict(
  caption="Use-Case Diagram of Module 5, Financial Ledger (UC45.1--UC45.25)",
  rows=[
   (["ST"], t("45.10")),
   (["ST"], t("45.8")),
   (["AC"], t("45.1", ("inc", t("45.2")), ("inc", t("45.3")), ("ext", t("45.4")),
                   ("inc", t("45.5")), ("inc", t("45.7")), ("ext", t("45.25")),
                   ("ext", t("45.11", ("inc", t("45.12")), ("inc", t("45.13")), ("ext", t("45.14")))),
                   ("inc", t("45.15", ("ext", t("45.16")), ("inc", t("45.18")))))),
   (["AC"], t("45.9")), (["AC"], t("45.17")),
   (["AC"], t("45.19", ("ext", t("45.20")))),
   (["AC"], t("45.21")), (["AC"], t("45.22")), (["AC"], t("45.23")), (["AC"], t("45.24")),
   (["OW"], t("45.6")),
  ],
  extra=[("gen", "45.8", "45.1")],
  actor_gen=[("OW", "AC")],
 ),
 "m6": dict(
  caption="Use-Case Diagram of Module 6, Fleet Telemetry and Routes (UC46.1--UC46.17)",
  rows=[
   (["MG"], t("46.1")), (["MG"], t("46.2")),
   (["MG"], t("46.3", ("inc", t("46.4")))),
   (["MG"], t("46.16")), (["MG"], t("46.8")),
   (["MG"], t("46.12", ("inc", t("46.14")), ("ext", t("46.15")))),
   (["MG"], t("46.13")),
   (["DR"], t("46.5", ("inc", t("46.17")))),
   (["DR"], t("46.6", ("ext", t("46.7")))),
   (["DR"], t("46.9", ("inc", t("46.11")))),
   (["GT"], t("46.10")),
  ],
  extra=[("inc", "46.10", "46.11")],
  actor_gen=[],
 ),
 "m712": dict(
  caption="Use-Case Diagram of Modules 7--12, Planned for FYP-II (UC47--UC52)",
  rows=[
   (["MG"], t("47")), (["MG"], t("48")), (["MG"], t("49")), (["MG"], t("50")), (["MG"], t("51")),
   (["OW"], t("52")),
  ],
  extra=[],
  actor_gen=[("OW", "MG")],
 ),
}

# ---------------------------------------------------------------------------
ROW = 1.4                     # vertical pitch of use cases (cm)
COLX = [4.6, 10.6, 16.6]        # centres of the use-case columns
EW, EH = 4.3, 1.1             # ellipse size
ACT_X = 0.0                    # actors that use the system
GEN_X = -2.0                   # actors drawn only for generalisation
TINY = 1e-9


def place(diag):
    """Return node positions {uc: (x, y)}, the edges and actor positions."""
    pos, edges, y = {}, [], 0.0

    def walk(node, depth, y0):
        uc, kids = node
        if not kids:
            pos[uc] = (COLX[depth], y0)
            return y0 + ROW
        y1 = y0
        ys = []
        for rel, sub in kids:
            ys.append(y1)
            y1 = walk(sub, depth + 1, y1)
            edges.append((rel, uc, sub[0]))
        kid_y = [pos[s[0]][1] for _, s in kids]
        pos[uc] = (COLX[depth], (kid_y[0] + kid_y[-1]) / 2)
        return y1

    rows_of = {}
    for actors, tree in diag["rows"]:
        y = walk(tree, 0, y)
        for a in actors:
            rows_of.setdefault(a, []).append(tree[0])
    for rel, a, b in diag["extra"]:
        edges.append((rel, a, b))
    act = {}
    for a, ucs in rows_of.items():
        ys = [pos[u][1] for u in ucs]
        act[a] = (ACT_X, (min(ys) + max(ys)) / 2)
    # two actors on the same use case (client and WhatsApp): spread them apart
    seen = {}
    for a, p in act.items():
        key = round(p[1], 3)
        if key in seen:
            act[a] = (ACT_X, p[1] + 0.85)
            act[seen[key]] = (ACT_X, p[1] - 0.85)
        seen[key] = a
    gen_only = [c for c, p in diag["actor_gen"] if c not in act] + [p for c, p in diag["actor_gen"] if p not in act and p not in [c for c, _ in diag["actor_gen"]]]
    if gen_only:
        target = [p for c, p in diag["actor_gen"] if c in gen_only][0]
        ty = act[target][1]
        n = len(gen_only)
        for i, a in enumerate(gen_only):
            act[a] = (GEN_X, ty + (i - (n - 1) / 2) * 1.5)
    assoc = [(a, u) for a, ucs in rows_of.items() for u in ucs]
    return pos, edges, act, assoc, y


def ell_point(c, toward):
    """Where a line to `toward` meets the ellipse around c: the east or west tip when the
    other end is in another column, so fans of lines never touch a neighbouring use case;
    the top or bottom when both are in the same column."""
    if abs(toward[0] - c[0]) > EW / 2:
        return (c[0] + (EW / 2 if toward[0] > c[0] else -EW / 2), c[1])
    if abs(toward[0] - c[0]) < 0.01:
        return (c[0], c[1] + (EH / 2 if toward[1] > c[1] else -EH / 2))
    dx, dy = toward[0] - c[0], toward[1] - c[1]
    a, b = EW / 2, EH / 2
    k = 1 / math.sqrt((dx / a) ** 2 + (dy / b) ** 2 + TINY)
    return (c[0] + dx * k, c[1] + dy * k)


def act_point(p, toward):
    # actor figure occupies about 0.5 x 1.1 cm around p
    if abs(toward[0] - p[0]) > 1.0:
        return (p[0] + (0.3 if toward[0] > p[0] else -0.3), p[1] - 0.04)
    dx, dy = toward[0] - p[0], toward[1] - p[1]
    k = min(abs(0.3 / dx) if dx else 9, abs(0.55 / dy) if dy else 9)
    return (p[0] + dx * k, p[1] + dy * k)


def seg_cross(a, b, c, d):
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (v > 1e-9) - (v < -1e-9)
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def seg_hits_ellipse(a, b, c, rx=None, ry=None):
    # sample the segment; the ends are already on other shapes
    for i in range(1, 40):
        t_ = i / 40
        x, y = a[0] + (b[0] - a[0]) * t_, a[1] + (b[1] - a[1]) * t_
        if ((x - c[0]) / (rx or EW / 2 + 0.05)) ** 2 + ((y - c[1]) / (ry or EH / 2 + 0.05)) ** 2 < 1:
            return True
    return False


def check(name, pos, segs, act):
    bad = []
    for i, (k1, a, b) in enumerate(segs):
        for k2, c, d in segs[i + 1:]:
            if set(k1) & set(k2):
                continue
            if seg_cross(a, b, c, d):
                bad.append(f"{name}: {k1} crosses {k2}")
        for u, p in pos.items():
            if u not in k1 and seg_hits_ellipse(a, b, p):
                bad.append(f"{name}: {k1} passes through UC{u}")
        for a_, p in act.items():
            if a_ not in k1 and seg_hits_ellipse(a, b, (p[0], p[1] + 0.1), 0.35, 0.65):
                bad.append(f"{name}: {k1} passes through actor {a_}")
    ys = sorted((p[0], p[1]) for p in pos.values())
    for i in range(len(ys)):
        for j in range(i + 1, len(ys)):
            if abs(ys[i][0] - ys[j][0]) < EW and abs(ys[i][1] - ys[j][1]) < EH:
                bad.append(f"{name}: use cases overlap at {ys[i]}")
    return bad


def wrap(name, width=25):
    words, lines, cur = name.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            lines.append(cur); cur = w
        else:
            cur = (cur + " " + w).strip()
    lines.append(cur)
    return "\\\\".join(lines)


def f(p):
    return f"({p[0]:.3f},{-p[1]:.3f})"


def draw(name, diag):
    pos, edges, act, assoc, height = place(diag)
    segs, out = [], []
    out.append("% Generated by tools/usecase_diagrams.py -- do not edit by hand.")
    out.append("\\begin{tikzpicture}[line width=0.45pt,"
               "ucn/.style={draw,ellipse,minimum width=%.2fcm,minimum height=%.2fcm,inner sep=0pt,align=center,font=\\scriptsize,fill=yellow!8},"
               "rel/.style={dashed,-{Stealth[length=4pt]}},lab/.style={font=\\tiny,fill=white,inner sep=0.5pt},"
               "gen/.style={-{Triangle[open,length=6pt,width=6pt]}}]" % (EW, EH))
    xs = [p[0] for p in pos.values()]
    top, bot = min(p[1] for p in pos.values()) - 1.2, max(p[1] for p in pos.values()) + 0.6
    out.append(f"\\draw[rounded corners=4pt] ({min(xs) - EW / 2 - 0.25:.3f},{-top:.3f}) rectangle ({max(xs) + EW / 2 + 0.25:.3f},{-bot:.3f});")
    out.append(f"\\node[font=\\small\\bfseries,anchor=north] at ({(min(xs) + max(xs)) / 2:.3f},{-top - 0.08:.3f}) {{PULSE}};")
    for u, p in pos.items():
        out.append(f"\\node[ucn] at {f(p)} {{\\textbf{{UC{u}}}\\\\{wrap(UC[u][0])}}};")
    for a, p in act.items():
        x, y = p[0], -p[1]
        out.append(f"\\begin{{scope}}[shift={{({x:.3f},{y + 0.12:.3f})}}]\\draw (0,0.35) circle (0.13); \\draw (0,0.22) -- (0,-0.15); "
                   f"\\draw (-0.22,0.08) -- (0.22,0.08); \\draw (0,-0.15) -- (-0.15,-0.42); \\draw (0,-0.15) -- (0.15,-0.42);"
                   f"\\node[font=\\scriptsize,align=center,below] at (0,-0.42) {{{ACTOR[a]}}};\\end{{scope}}")
    for a, u in assoc:
        s, e = act_point(act[a], pos[u]), ell_point(pos[u], act[a])
        segs.append(((a, u), s, e))
        out.append(f"\\draw {f(s)} -- {f(e)};")
    for rel, p, c in edges:
        A, B = pos[p], pos[c]
        if rel == "inc":
            s, e, lab, sty = ell_point(A, B), ell_point(B, A), "include", "rel"
        elif rel == "ext":
            s, e, lab, sty = ell_point(B, A), ell_point(A, B), "extend", "rel"
        else:  # gen: child -> parent; in rows the parent is p
            s, e, lab, sty = ell_point(B, A), ell_point(A, B), None, "gen"
        segs.append(((p, c), s, e))
        # label near the child end, where the lines of a fan are furthest apart
        ch, other = (e, s) if rel == "inc" else (s, e)
        share = sum(1 for r2, p2, c2 in edges if c2 == c and r2 != "gen") > 1   # lines meet at the child
        k = 0.7 if share else 0.2
        mid = (ch[0] + (other[0] - ch[0]) * k, ch[1] + (other[1] - ch[1]) * k)
        out.append(f"\\draw[{sty}] {f(s)} -- {f(e)};")
        if lab:
            out.append(f"\\node[lab] at {f(mid)} {{$\\ll${lab}$\\gg$}};")
    for c, p in diag["actor_gen"]:
        s, e = act_point(act[c], act[p]), act_point(act[p], act[c])
        if abs(act[c][0] - act[p][0]) < 0.1:      # stacked actors: from the head of one to below the name of the other
            down = act[c][1] < act[p][1]
            lines_c = ACTOR[c].count("\\\\") + 1
            lines_p = ACTOR[p].count("\\\\") + 1
            s = (act[c][0], act[c][1] + 0.5 + 0.35 * lines_c) if down else (act[c][0], act[c][1] - 0.68)
            e = (act[p][0], act[p][1] - 0.68) if down else (act[p][0], act[p][1] + 0.5 + 0.35 * lines_p)
        segs.append(((c, p), s, e))
        out.append(f"\\draw[gen] {f(s)} -- {f(e)};")
    out.append("\\end{tikzpicture}")
    return out, check(name, pos, segs, act), pos


def roles():
    """Who starts each use case, or which use case it belongs to."""
    who = {}

    def walk(node, actors):
        uc, kids = node
        for rel, sub in kids:
            word = {"inc": "Included by", "ext": "Extends", "gen": "Kind of"}[rel]
            who.setdefault(sub[0], f"{word} UC{uc}")
            walk(sub, None)
        if actors:
            who[uc] = ", ".join(ACTOR_PLAIN[a] for a in actors)

    for diag in D.values():
        for actors, tree in diag["rows"]:
            walk(tree, actors)
    return who


def key(u):
    return tuple(int(x) for x in u.split("."))


def write_traceability():
    who = roles()
    rows = []
    for u in sorted(UC, key=key):
        name, tables = UC[u]
        rows.append(f"UC{u} & {name} & FR{u} & {who[u]} & {tables}\\\\")
    body = "\n".join(rows)
    tex = ("% Generated by tools/usecase_diagrams.py -- do not edit by hand.\n"
           "\\footnotesize\n\\begin{longtable}{P{1.2cm}P{3.9cm}P{1.25cm}P{3.0cm}P{4.3cm}}\n"
           "\\lthead{Traceability of Use Cases to Requirements and ERD Tables}{tab:trace}"
           "{\\textbf{UC} & \\textbf{Use Case Name} & \\textbf{FR} & \\textbf{Started By} & \\textbf{ERD Tables Used}}{5}\n"
           + body + "\n\\end{longtable}\\normalsize\n")
    (HERE / "chapters" / "ch4-traceability.tex").write_text(tex)


def main():
    seen, problems, figs = {}, [], {}
    for name, diag in D.items():
        out, bad, pos = draw(name, diag)
        problems += bad
        for u in pos:
            if u in seen:
                problems.append(f"UC{u} appears in {seen[u]} and {name}")
            seen[u] = name
        figs[name] = out
    missing = set(UC) - set(seen)
    if missing:
        problems.append(f"use cases not in any diagram: {sorted(missing)}")
    if problems:
        print("\n".join(problems))
        sys.exit("checks failed; nothing written")
    for name, out in figs.items():
        (HERE / "figures" / f"uc-{name}.tex").write_text("\n".join(out) + "\n")
    write_traceability()
    print(f"{len(UC)} use cases in {len(D)} diagrams; all checks passed")


if __name__ == "__main__":
    main()
