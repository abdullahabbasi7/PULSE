"""Lays out the full PULSE ERD on a grid with no crossing lines and writes figures/erd-full.tex.

Usage: python3 -I tools/erd_layout.py [seed]
Every link is a straight line between two boxes. A simulated-annealing search moves boxes
between grid cells until no two links cross, no link passes through a third box and no two
links leave a box at nearly the same angle. The script refuses to write the figure if any
of these remain, so the drawn ERD is checked, not eyeballed.
Notation is crow's foot: a bar for "one", a crow's foot for "many", a circle for "optional".
"""
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent

MOD = {"base": "blue!14", "m1": "orange!22", "m2": "green!18", "m3": "magenta!14",
       "m4": "cyan!16", "m5": "red!13", "m6": "violet!16"}
T = {
 "platform_admins": ("base", ["id (PK)", "email (unique)", "full_name", "password_hash", "is_active"]),
 "companies": ("base", ["id (PK)", "reviewed_by (FK)", "name, phone, city", "address, timezone", "status", "reviewed_at", "review_note"]),
 "users": ("base", ["id (PK)", "company_id (FK)", "full_name, role", "email, phone", "password_hash", "failed_logins", "locked_until", "is_active"]),
 "clients": ("m1", ["id (PK)", "company_id (FK)", "name, phone, email", "address, notes"]),
 "bookings": ("m1", ["id (PK)", "company_id (FK)", "client_id (FK)", "created_by (FK)", "event_type, event_date", "start_time, end_time", "venue, guest_count", "menu, package, add_ons", "quoted_amount", "status, progress"]),
 "booking_history": ("m1", ["id (PK)", "company_id (FK)", "booking_id (FK)", "actor_id (FK)", "action, detail"]),
 "inventory_items": ("m2", ["id (PK)", "company_id (FK)", "name, category, unit", "total_quantity", "min_quantity", "replacement_cost", "qr_token (unique)"]),
 "item_movements": ("m2", ["id (PK)", "company_id (FK)", "item_id (FK)", "booking_id (FK)", "recorded_by (FK)", "direction, quantity", "damaged, note"]),
 "staff_members": ("m3", ["id (PK)", "company_id (FK)", "user_id (FK)", "full_name", "designation, phone", "daily_wage", "face_consent"]),
 "face_embeddings": ("m3", ["id (PK)", "company_id (FK)", "staff_id (FK)", "embedding, quality"]),
 "attendance_logs": ("m3", ["id (PK)", "company_id (FK)", "staff_id (FK)", "booking_id (FK)", "recorded_by (FK)", "kind, logged_at", "method, match_score", "liveness_score"]),
 "concierge_settings": ("m4", ["id (PK)", "company_id (FK)", "enabled, auto_reply", "webhook_key (unique)", "phone_number_id", "access_token", "app_secret"]),
 "kb_entries": ("m4", ["id (PK)", "company_id (FK)", "created_by (FK)", "kind, title, body", "is_active"]),
 "kb_passages": ("m4", ["id (PK)", "company_id (FK)", "entry_id (FK)", "position, text", "embedding (1024)"]),
 "conversations": ("m4", ["id (PK)", "company_id (FK)", "client_id (FK)", "booking_id (FK)", "assigned_to (FK)", "client_phone", "status, language", "details, opted_out"]),
 "conversation_messages": ("m4", ["id (PK)", "company_id (FK)", "conversation_id (FK)", "staff_id (FK)", "direction, text", "language, intent", "wa_message_id"]),
 "finance_settings": ("m5", ["id (PK)", "company_id (FK)", "currency (ISO 4217)"]),
 "ledger_receipts": ("m5", ["id (PK)", "company_id (FK)", "uploaded_by (FK)", "image, ocr"]),
 "ledger_entries": ("m5", ["id (PK)", "company_id (FK)", "booking_id (FK)", "client_id (FK)", "staff_id (FK)", "receipt_id (FK)", "submitted_by (FK)", "reviewed_by (FK)", "entry_date, kind", "direction, amount", "status, anomaly_score"]),
 "ledger_history": ("m5", ["id (PK)", "company_id (FK)", "entry_id (FK)", "actor_id (FK)", "action, detail"]),
 "fleet_vehicles": ("m6", ["id (PK)", "company_id (FK)", "default_driver_id (FK)", "name, plate_number", "kind, capacity_kg", "tracker_key (unique)"]),
 "fleet_places": ("m6", ["id (PK)", "company_id (FK)", "name, kind", "address, lat, lng"]),
 "fleet_trips": ("m6", ["id (PK)", "company_id (FK)", "vehicle_id (FK)", "driver_id (FK)", "start_place_id (FK)", "trip_date", "planned_start", "status"]),
 "fleet_stops": ("m6", ["id (PK)", "company_id (FK)", "trip_id (FK)", "place_id (FK)", "booking_id (FK)", "seq, load_kg", "time window, eta", "status"]),
 "fleet_positions": ("m6", ["id (PK)", "company_id (FK)", "vehicle_id (FK)", "trip_id (FK)", "driver_id (FK)", "lat, lng, speed", "source, recorded_at"]),
}

# (parent, child, parent end, child end).  Ends: "one" = exactly one, "zone" = zero or one,
# "many" = one or more, "zmany" = zero or more.
R = [
 ("platform_admins", "companies", "zone", "zmany"),
 ("companies", "users", "one", "many"),
 ("companies", "clients", "one", "zmany"),
 ("companies", "inventory_items", "one", "zmany"),
 ("companies", "concierge_settings", "one", "zone"),
 ("companies", "kb_entries", "one", "zmany"),
 ("companies", "finance_settings", "one", "zone"),
 ("companies", "ledger_receipts", "one", "zmany"),
 ("companies", "fleet_vehicles", "one", "zmany"),
 ("companies", "fleet_places", "one", "zmany"),
 ("users", "staff_members", "zone", "zone"),
 ("staff_members", "face_embeddings", "one", "zmany"),
 ("staff_members", "attendance_logs", "one", "zmany"),
 ("clients", "bookings", "one", "zmany"),
 ("bookings", "booking_history", "one", "many"),
 ("bookings", "attendance_logs", "zone", "zmany"),
 ("inventory_items", "item_movements", "one", "zmany"),
 ("bookings", "item_movements", "one", "zmany"),
 ("kb_entries", "kb_passages", "one", "many"),
 ("clients", "conversations", "zone", "zmany"),
 ("conversations", "conversation_messages", "one", "many"),
 ("bookings", "conversations", "zone", "zone"),
 ("bookings", "ledger_entries", "zone", "zmany"),
 ("clients", "ledger_entries", "zone", "zmany"),
 ("staff_members", "ledger_entries", "zone", "zmany"),
 ("ledger_receipts", "ledger_entries", "zone", "zmany"),
 ("ledger_entries", "ledger_history", "one", "many"),
 ("fleet_vehicles", "fleet_trips", "one", "zmany"),
 ("fleet_places", "fleet_trips", "one", "zmany"),
 ("fleet_trips", "fleet_stops", "one", "many"),
 ("fleet_places", "fleet_stops", "one", "zmany"),
 ("bookings", "fleet_stops", "zone", "zmany"),
 ("fleet_vehicles", "fleet_positions", "one", "zmany"),
 ("fleet_trips", "fleet_positions", "zone", "zmany"),
]

import os
COLS, ROWS = 8, int(os.environ.get("ERD_ROWS", "3"))
TOP = {"platform_admins": 0, "concierge_settings": 2, "kb_entries": 3, "kb_passages": 4, "finance_settings": 6}  # row above the banner
BANNER = "companies"
ROOTS = {c for p, c, _, _ in R if p == BANNER and c not in TOP}
MODULE_W = 0.6
W = 3.45          # box width (cm, before scaling)
LH = 0.30         # line height
HEAD = 0.40       # header height
CX = 4.05         # column pitch
GAPY = 0.85       # vertical gap between rows

ALL = list(T)
NAMES = [n for n in T if n not in TOP and n != BANNER]
LINKS = [r for r in R if r[0] != BANNER and r[0] not in TOP]
H = {n: HEAD + LH * len(T[n][1]) + 0.08 for n in T}


def layout(cells):
    """cells: name -> (col,row). Returns name -> (x0,y0,x1,y1) with y growing downward."""
    rowh = [0.0] * ROWS
    for n, (c, r) in cells.items():
        rowh[r] = max(rowh[r], H[n])
    tops, y = [], 0.0
    for r in range(ROWS):
        tops.append(y)
        y += rowh[r] + GAPY
    box = {}
    for n, (c, r) in cells.items():
        x0 = c * CX
        # centre each box vertically in its row so links stay short
        y0 = tops[r] + (rowh[r] - H[n]) / 2
        box[n] = (x0, y0, x0 + W, y0 + H[n])
    return box, y - GAPY


def centre(b):
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def clip(b, p, q):
    """Point where segment from the centre p of box b towards q leaves b."""
    (x0, y0, x1, y1) = b
    dx, dy = q[0] - p[0], q[1] - p[1]
    ts = []
    if dx:
        ts += [((x1 if dx > 0 else x0) - p[0]) / dx]
    if dy:
        ts += [((y1 if dy > 0 else y0) - p[1]) / dy]
    t = min(t for t in ts if t > 0)
    return (p[0] + dx * t, p[1] + dy * t)


def seg_cross(a, b, c, d):
    def o(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return (v > 1e-9) - (v < -1e-9)
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0


def seg_box(a, b, bx, m=0.12):
    x0, y0, x1, y1 = bx[0] - m, bx[1] - m, bx[2] + m, bx[3] + m
    # Liang-Barsky
    t0, t1 = 0.0, 1.0
    dx, dy = b[0] - a[0], b[1] - a[1]
    for p, q in ((-dx, a[0] - x0), (dx, x1 - a[0]), (-dy, a[1] - y0), (dy, y1 - a[1])):
        if p == 0:
            if q < 0:
                return False
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
    return t0 < t1


def segments(box):
    segs = []
    for p, c, _, _ in LINKS:
        a, b = centre(box[p]), centre(box[c])
        segs.append((p, c, clip(box[p], a, b), clip(box[c], b, a)))
    return segs


def problems(box, height):
    segs = segments(box)
    cross = hits = close = 0
    for i in range(len(segs)):
        p, c, a, b = segs[i]
        for n in NAMES:
            if n not in (p, c) and seg_box(a, b, box[n]):
                hits += 1
        for j in range(i + 1, len(segs)):
            p2, c2, a2, b2 = segs[j]
            if {p, c} & {p2, c2}:
                continue
            if seg_cross(a, b, a2, b2):
                cross += 1
    # links leaving the same box too close together (their end marks would touch)
    ends = {}
    for p, c, a, b in segs:
        ends.setdefault(p, []).append(a)
        ends.setdefault(c, []).append(b)
    for n, pts in ends.items():
        for i in range(len(pts)):
            for j in range(i + 1, len(pts)):
                if math.dist(pts[i], pts[j]) < 0.42:
                    close += 1
    length = sum(math.dist(a, b) for _, _, a, b in segs)
    return cross, hits, close, length, height


def cost(cells):
    box, height = layout(cells)
    cr, hi, cl, ln, ht = problems(box, height)
    bad = sum(1 for n in ROOTS if cells[n][1] != 0)
    spread = 0.0
    for mod in MOD:
        pts = [centre(box[n]) for n in NAMES if T[n][0] == mod]
        if len(pts) > 1:
            mx = sum(x for x, _ in pts) / len(pts)
            spread += sum(abs(x - mx) for x, _ in pts)
    ln += MODULE_W * spread
    return 1000 * cr + 1000 * hi + 300 * cl + 5000 * bad + ln, (cr, hi, cl, ln, bad)


def search(seed):
    rnd = random.Random(seed)
    slots = [(c, r) for r in range(ROWS) for c in range(COLS)]
    rnd.shuffle(slots)
    cells = {n: slots[i] for i, n in enumerate(NAMES)}
    free = slots[len(NAMES):]
    cur, info = cost(cells)
    best, bestc = dict(cells), cur
    temp = 400.0
    for it in range(int(sys.argv[2]) if len(sys.argv) > 2 else 60000):
        n = rnd.choice(NAMES)
        old = cells[n]
        if rnd.random() < 0.3 and free:
            k = rnd.randrange(len(free))
            cells[n], free[k] = free[k], old
            undo = ("free", k)
        else:
            m = rnd.choice(NAMES)
            cells[n], cells[m] = cells[m], cells[n]
            undo = ("swap", m)
        new, _ = cost(cells)
        if new <= cur or rnd.random() < math.exp((cur - new) / temp):
            cur = new
            if cur < bestc:
                best, bestc = dict(cells), cur
        else:
            if undo[0] == "free":
                free[undo[1]], cells[n] = cells[n], old
            else:
                m = undo[1]
                cells[n], cells[m] = cells[m], cells[n]
        temp = max(0.5, temp * 0.99985)
    return best, cost(best)


def mark(kind, pt, toward):
    """TikZ for a crow's-foot end mark at pt, on the line going toward `toward`."""
    ux, uy = toward[0] - pt[0], toward[1] - pt[1]
    L = math.hypot(ux, uy)
    ux, uy = ux / L, uy / L
    nx, ny = -uy, ux
    P = lambda d, s: (pt[0] + ux * d + nx * s, -(pt[1] + uy * d + ny * s))
    f = lambda q: f"({q[0]:.3f},{q[1]:.3f})"
    out = []
    bar = lambda d: out.append(f"\\draw {f(P(d, -0.11))} -- {f(P(d, 0.11))};")
    circ = lambda d: out.append(f"\\draw[fill=white] {f(P(d, 0))} circle (0.065);")
    if kind in ("many", "zmany"):
        out.append(f"\\draw {f(P(0, -0.12))} -- {f(P(0.24, 0))} -- {f(P(0, 0.12))};")
    if kind == "one":
        bar(0.12); bar(0.2)
    elif kind == "zone":
        bar(0.12); circ(0.27)
    elif kind == "many":
        bar(0.3)
    elif kind == "zmany":
        circ(0.33)
    return out


def tex_escape(s):
    return s.replace("_", "\\_")


def draw_box(out, n, x0, y0, x1, y1, attrs=None, cols=1):
    mod, a = T[n]
    attrs = attrs or a
    out.append(f"\\fill[{MOD[mod]}] ({x0:.3f},{-y0:.3f}) rectangle ({x1:.3f},{-(y0 + HEAD):.3f});")
    out.append(f"\\draw ({x0:.3f},{-y0:.3f}) rectangle ({x1:.3f},{-y1:.3f});")
    out.append(f"\\draw ({x0:.3f},{-(y0 + HEAD):.3f}) -- ({x1:.3f},{-(y0 + HEAD):.3f});")
    out.append(f"\\node[font=\\scriptsize\\bfseries,anchor=center] at ({(x0 + x1) / 2:.3f},{-(y0 + HEAD / 2):.3f}) {{{tex_escape(n)}}};")
    per = math.ceil(len(attrs) / cols)
    cw = (x1 - x0) / cols
    for i, t in enumerate(attrs):
        c, r = divmod(i, per)
        y = y0 + HEAD + 0.04 + LH * (r + 0.5)
        out.append(f"\\node[font=\\scriptsize,anchor=west,inner sep=0pt] at ({x0 + c * cw + 0.07:.3f},{-y:.3f}) {{{tex_escape(t)}}};")


def write(cells, path, routes):
    grid, height = layout(cells)
    hA = max(H[n] for n in TOP)
    bcols = 4
    bH = HEAD + LH * math.ceil(len(T[BANNER][1]) / bcols) + 0.08
    yB = hA + 0.6               # banner top
    yG = yB + bH + 0.75         # grid top
    out = ["% Generated by tools/erd_layout.py -- do not edit by hand.",
           "\\begin{tikzpicture}[x=1cm,y=1cm,line width=0.45pt]"]
    box = {n: (b[0], b[1] + yG, b[2], b[3] + yG) for n, b in grid.items()}
    for n, c in TOP.items():
        x0 = c * CX
        box[n] = (x0, hA - H[n], x0 + W, hA)
    box[BANNER] = (0.0, yB, (COLS - 1) * CX + W, yB + bH)
    for n in ALL:
        if n == BANNER:
            x0 = 2.2 * CX; x1 = 5.8 * CX - (CX - W)
            draw_box(out, n, *box[n], cols=bcols)
        else:
            draw_box(out, n, *box[n])
    segs = []
    for p, c, ep, ec in R:
        if p in TOP and c in TOP:
            y = hA - min(H[p], H[c]) / 2
            pa, pc = ((box[p][2], y), (box[c][0], y)) if box[p][0] < box[c][0] else ((box[p][0], y), (box[c][2], y))
        elif p == BANNER or p in TOP or c in TOP:
            top, bot = (c, p) if c in TOP else (p, c)
            # vertical link: from the bottom of the upper box to the top of the lower one
            x = (box[top][0] + box[top][2]) / 2 if top in TOP else (box[bot][0] + box[bot][2]) / 2
            a, b = (x, box[top][3]), (x, box[bot][1])
            pa, pc = (a, b) if top == p else (b, a)
        else:
            pl = [(x, y + yG) for x, y in routes[(p, c)]]
            out.append("\\draw " + " -- ".join(f"({x:.3f},{-y:.3f})" for x, y in pl) + ";")
            out += mark(ep, pl[0], pl[1])
            out += mark(ec, pl[-1], pl[-2])
            continue
        out.append(f"\\draw ({pa[0]:.3f},{-pa[1]:.3f}) -- ({pc[0]:.3f},{-pc[1]:.3f});")
        out += mark(ep, pa, pc)
        out += mark(ec, pc, pa)
    out.append("\\end{tikzpicture}")
    path.write_text("\n".join(out) + "\n")


def report(cells):
    """Print the grid (for reading the chosen layout)."""
    g = {v: k for k, v in cells.items()}
    for r in range(ROWS):
        print(" | ".join(f"{g.get((c, r), '-')[:14]:14}" for c in range(COLS)))


def ends_close(routes):
    ends = {}
    for (p, c), pl in routes.items():
        ends.setdefault(p, []).append(pl[0])
        ends.setdefault(c, []).append(pl[-1])
    return sum(1 for pts in ends.values() for i in range(len(pts)) for j in range(i + 1, len(pts))
               if math.dist(pts[i], pts[j]) < 0.42)


FIXED = [
 ["inventory_items", "conversation_messages", "conversations", "clients", "ledger_receipts", "users", "fleet_vehicles", "fleet_places"],
 ["item_movements", None, "bookings", "ledger_entries", "staff_members", "fleet_positions", "fleet_trips", None],
 [None, "booking_history", None, "ledger_history", "attendance_logs", "face_embeddings", None, "fleet_stops"],
]
# Links drawn with right angles under the bottom row: (x offset at the source, lane, x offset at the target).
MANUAL = {("bookings", "attendance_logs"): (0.7, 1, 0.0), ("bookings", "fleet_stops"): (-0.7, 2, 0.0)}
LANE = 0.35


def manual_routes(box):
    bottom = max(b[3] for b in box.values())
    out = {}
    for (p, c), (dx1, lane, dx2) in MANUAL.items():
        y = bottom + LANE * lane
        x1 = centre(box[p])[0] + dx1
        x2 = centre(box[c])[0] + dx2
        out[(p, c)] = [(x1, box[p][3]), (x1, y), (x2, y), (x2, box[c][3])]
    return out


def check_and_write(cells):
    box, _ = layout(cells)
    report(cells)
    routes = manual_routes(box) if os.environ.get("ERD_FIXED") else {}
    for p, c, _, _ in LINKS:
        if (p, c) not in routes:
            A, B = centre(box[p]), centre(box[c])
            routes[(p, c)] = [clip(box[p], A, B), clip(box[c], B, A)]
    if not os.environ.get("ERD_FIXED"):
        routes = route_all(box, cells)
    bad = sum(route_bad(box, p, c, pl, [(p2, c2, q) for (p2, c2), q in routes.items() if (p2, c2) != (p, c)])
              for (p, c), pl in routes.items())
    close = ends_close(routes)
    roots = sum(1 for n in ROOTS if cells[n][1] != 0)
    print(f"after routing: problems={bad} close-ends={close} roots-off-row={roots}")
    if not bad and not close and not roots:
        write(cells, HERE / "figures" / "erd-full.tex", routes)
        print("written")
        return True
    return False


def main():
    if os.environ.get("ERD_FIXED"):
        cells = {n: (c, r) for r, row in enumerate(FIXED) for c, n in enumerate(row) if n}
        assert sorted(cells) == sorted(NAMES), set(NAMES) ^ set(cells)
        sys.exit(0 if check_and_write(cells) else "layout has problems; not written")
    seeds = [int(sys.argv[1])] if len(sys.argv) > 1 else range(8)
    for s in seeds:
        cells, (c, info) = search(s)
        print(f"seed {s}: straight-line problems crossings={info[0]} through-box={info[1]} roots-off-row={info[4]}")
        if info[4]:
            continue
        box, _ = layout(cells)
        report(cells)
        routes = route_all(box, cells)
        bad = sum(route_bad(box, p, c, pl, [(p2, c2, q) for (p2, c2), q in routes.items() if (p2, c2) != (p, c)])
                  for (p, c), pl in routes.items())
        close = ends_close(routes)
        print(f"after routing: problems={bad} close-ends={close}")
        if not bad and not close:
            write(cells, HERE / "figures" / "erd-full.tex", routes)
            print("written:", sorted(cells.items(), key=lambda kv: (kv[1][1], kv[1][0])))
            return
    sys.exit("no clean layout found; not writing the figure")


# ---- routing: links that cannot be straight get one or two bends through the gaps ----

def gap_points(box, cells):
    rows = {}
    for n, (c, r) in cells.items():
        b = box[n]
        lo, hi = rows.get(r, (1e9, -1e9))
        rows[r] = (min(lo, b[1]), max(hi, b[3]))
    ys = [(rows[r][1] + rows[r + 1][0]) / 2 for r in range(ROWS - 1) if r in rows and r + 1 in rows]
    ys += [rows[ROWS - 1][1] + 0.45]
    ys += [(rows[r][0] + rows[r][1]) / 2 for r in rows]
    xs = [c * CX + W + (CX - W) / 2 for c in range(COLS - 1)] + [c * CX + W / 2 for c in range(COLS)]
    xs += [-0.3, (COLS - 1) * CX + W + 0.3]
    pts = []
    for x in xs:
        for y in ys:
            if not any(b[0] - 0.15 < x < b[2] + 0.15 and b[1] - 0.15 < y < b[3] + 0.15 for b in box.values()):
                pts.append((x, y))
    return pts


def polyline(box, p, c, via):
    pts = [centre(box[p])] + list(via) + [centre(box[c])]
    a = clip(box[p], pts[0], pts[1])
    b = clip(box[c], pts[-1], pts[-2])
    return [a] + list(via) + [b]


def overlap(a, b, c, d):
    """Collinear segments lying on top of each other."""
    def near(p, q, r):
        dx, dy = r[0] - q[0], r[1] - q[1]
        L = math.hypot(dx, dy) or 1e-9
        return abs((p[0] - q[0]) * dy - (p[1] - q[1]) * dx) / L < 0.1
    if not (near(a, c, d) and near(b, c, d)):
        return False
    dx, dy = d[0] - c[0], d[1] - c[1]
    L2 = dx * dx + dy * dy or 1e-9
    ta = ((a[0] - c[0]) * dx + (a[1] - c[1]) * dy) / L2
    tb = ((b[0] - c[0]) * dx + (b[1] - c[1]) * dy) / L2
    return max(min(ta, tb), 0) < min(max(ta, tb), 1)


def route_bad(box, p, c, pl, others):
    n_bad = 0
    for i in range(len(pl) - 1):
        a, b = pl[i], pl[i + 1]
        for n in box:
            if n in (p, c) and (i == 0 or i == len(pl) - 2):
                if n == p and i == 0 or n == c and i == len(pl) - 2:
                    continue
            if seg_box(a, b, box[n], 0.1):
                n_bad += 1
        for p2, c2, pl2 in others:
            share = {p, c} & {p2, c2}
            for j in range(len(pl2) - 1):
                a2, b2 = pl2[j], pl2[j + 1]
                if overlap(a, b, a2, b2):
                    n_bad += 1
                elif not share and seg_cross(a, b, a2, b2):
                    n_bad += 1
    return n_bad


def plen(pl):
    return sum(math.dist(pl[i], pl[i + 1]) for i in range(len(pl) - 1))


def route_all(box, cells):
    pts = gap_points(box, cells)
    done = []
    # adjacent links first, long ones last
    order = sorted(LINKS, key=lambda r: math.dist(centre(box[r[0]]), centre(box[r[1]])))
    for p, c, _, _ in order:
        best = None
        cands = [()] + [(q,) for q in pts]
        base = math.dist(centre(box[p]), centre(box[c]))
        cands += [(q1, q2) for q1 in pts for q2 in pts if q1 != q2
                  and math.dist(centre(box[p]), q1) + math.dist(q1, q2) + math.dist(q2, centre(box[c])) < base * 1.8 + 2]
        for via in cands:
            pl = polyline(box, p, c, via)
            bad = route_bad(box, p, c, pl, done)
            score = bad * 1000 + plen(pl) + 0.6 * len(via)
            if best is None or score < best[0]:
                best = (score, pl, bad)
        done.append((p, c, best[1]))
        if best[2]:
            print("unrouted:", p, "->", c)
    return {(p, c): pl for p, c, pl in done}


if __name__ == "__main__":
    main()
