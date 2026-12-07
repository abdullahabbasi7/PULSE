"""Writes chapters/ch5-tables.tex in the department format (field table plus keys table).

Usage: python3 -I tools/datadict.py tools/columns.txt tools/keys.txt
columns.txt: table|column|data_type|char_len|num_precision|num_scale|default|nullable|format_type
keys.txt:    table|PRIMARY KEY/UNIQUE/FOREIGN KEY|columns|referenced table
Both were read from a database migrated to the latest heads (0012_loss_charges).
"""
import sys
from collections import OrderedDict
from pathlib import Path

D = {
 "id": "Primary key (random UUID)", "company_id": "Company the row belongs to (row-level security)",
 "created_at": "When the row was created", "updated_at": "When the row was last changed",
 "access_token": "WhatsApp access token (write-only)", "accuracy_m": "GPS accuracy in metres",
 "action": "What was done", "actor_id": "User who did it", "add_ons": "Extras such as stage or generator",
 "address": "Postal address", "amount": "Amount in the company's currency", "analysis": "Alternatives, details, sources and hand-off",
 "anomaly_note": "Reviewer's note on the flag", "anomaly_reasons": "Plain reasons for the flag", "anomaly_reviewed_at": "When the flag was reviewed",
 "anomaly_reviewed_by": "User who reviewed the flag", "anomaly_score": "Isolation Forest score", "anomaly_status": "none, flagged, cleared or confirmed",
 "app_secret": "Secret for webhook signatures (write-only)", "arrived_at": "Actual arrival time", "assigned_to": "Staff member handling the chat",
 "auto_reply": "Assistant may reply by itself", "avatar": "Small profile photo (data URL)", "body": "Entry text", "booking_id": "Linked booking",
 "cancel_reason": "Why the trip was cancelled", "capacity_kg": "Load capacity", "category": "Item category", "channel": "whatsapp or simulator",
 "city": "City", "client_id": "Linked client", "client_name": "Client's WhatsApp or record name", "client_phone": "Client mobile, international format",
 "condition_note": "Condition of the stock", "conversation_id": "Conversation the message belongs to", "created_by": "User who created the row",
 "currency": "ISO 4217 currency code", "daily_wage": "Wage for one day present", "damaged": "Pieces returned broken", "default_driver_id": "Usual driver",
 "delivery": "received, sent, failed, simulated or not sent", "delivery_error": "Error from WhatsApp, if any", "departed_at": "When the vehicle left the stop",
 "description": "Free-text description", "designation": "Job title in the workforce", "detail": "Details of the change", "details": "Event details collected so far",
 "direction": "in or out", "display_phone": "WhatsApp number shown to staff", "driver_id": "Driver (user with the driver role)", "email": "Sign-in email",
 "embedding": "Vector used for matching", "enabled": "Concierge accepts messages", "end_time": "Event end time", "ended_at": "When the trip ended",
 "entry_date": "Date of the payment", "entry_id": "Ledger entry changed", "eta": "Latest arrival estimate", "event_date": "Date of the event",
 "event_type": "Wedding, mehndi, walima and so on", "face_consent": "Consent to face check-in recorded", "face_enrolled_at": "When the face was registered",
 "failed_logins": "Wrong passwords in a row", "from_plan": "Created from an approved route plan", "full_name": "Full name", "guest_count": "Number of guests",
 "handoff_reason": "Why the chat went to staff", "heading": "Direction of travel in degrees", "image": "Image bytes (JPEG, no EXIF)",
 "inquiry_text": "Original client message", "intent": "Detected intent", "intent_confidence": "Confidence of the intent", "is_active": "Row is in use",
 "item_id": "Inventory item", "job_title": "Job title shown on the profile", "kind": "Type of row (see the CHECK constraint)", "language": "en, ur or roman-ur",
 "last_client_message_at": "Last message from the client", "last_message_at": "Last message in the chat", "lat": "Latitude", "liveness_score": "Head-turn spread",
 "lng": "Longitude", "load_kg": "Load for this stop", "locked_until": "Sign-in locked until", "logged_at": "Time of the check", "logo_url": "Company logo",
 "match_score": "Cosine similarity of the best match", "menu": "Menu ordered", "method": "How it was recorded or paid", "min_quantity": "Alert level",
 "name": "Name", "note": "Note", "notes": "Notes", "ocr": "What the receipt reader found", "ocr_used": "Receipt reader filled the form", "opted_out": "Client sent STOP",
 "package": "Package ordered", "party_name": "Supplier or other party", "password_changed_at": "Tokens issued before this are refused",
 "password_hash": "Salted scrypt hash", "phone": "Mobile number, international format", "phone_number_id": "WhatsApp phone number ID", "place_id": "Place visited",
 "planned_arrival": "Arrival planned when saved", "planned_km": "Planned distance", "planned_minutes": "Planned driving time", "planned_start": "Planned departure",
 "plate_number": "Registration number", "position": "Order of the passage", "progress": "scheduled to done (live board)", "purpose": "deliver, pickup, setup, collect, other",
 "qr_token": "Random token printed in the QR label", "quality": "Consistency of the registration photos", "quantity": "Pieces moved",
 "quoted_amount": "Price quoted to the client", "receipt_id": "Receipt photo", "recorded_at": "Time the fix was taken", "recorded_by": "User who recorded it",
 "reference": "Cheque or transfer reference", "review_note": "Reason given with the decision", "reviewed_at": "When it was reviewed", "reviewed_by": "Who reviewed it",
 "role": "owner, manager, staff, driver or accounts", "sender": "client, assistant or staff", "seq": "Stop number in the trip", "service_minutes": "Minutes needed on site",
 "site": "Where the check was made", "source": "phone, tracker or simulator", "speed_kmh": "Speed", "staff_id": "Staff member", "start_place_id": "Where the trip starts",
 "start_time": "Event start time", "started_at": "When the trip started", "status": "Current state (see the CHECK constraint)", "submitted_by": "User who entered or claimed it",
 "text": "Text", "timezone": "IANA time zone of the company", "title": "Title", "total_quantity": "Pieces owned", "tracker_key": "Secret key of a fitted tracker",
 "trip_date": "Date of the trip", "trip_id": "Trip", "unit": "Unit of count", "unread": "Client messages not yet read", "uploaded_by": "User who uploaded it",
 "user_id": "Linked user account", "vehicle_id": "Vehicle", "venue": "Event venue", "verify_token": "Token for Meta's webhook check", "void_reason": "Why the entry was voided",
 "wa_message_id": "WhatsApp message ID (drops repeats)", "webhook_key": "Secret part of the webhook address", "welcome_note": "Extra line after the greeting",
 "window_end": "Latest arrival allowed", "window_start": "Earliest arrival allowed",
}
TABLE_NOTES = {"companies": {"status": "pending, active, rejected or suspended", "name": "Company name"},
               "bookings": {"status": "inquiry, quoted, confirmed, in progress, completed, cancelled"},
               "conversations": {"status": "bot, waiting, staff or closed"},
               "ledger_entries": {"status": "pending, posted, rejected or void", "kind": "Entry type, for example fuel or wage"},
               "fleet_trips": {"status": "planned, in progress, completed or cancelled"},
               "fleet_stops": {"status": "pending, arrived, done or skipped"},
               "kb_passages": {"embedding": "1,024-number vector (HNSW cosine index)"},
               "face_embeddings": {"embedding": "128-number SFace embedding"},
               "attendance_logs": {"kind": "in or out", "method": "face or manual"}}
GROUPS = [("Platform base", ["companies", "platform_admins", "users"]),
          ("Module 1", ["clients", "bookings", "booking_history"]),
          ("Module 2", ["inventory_items", "item_movements"]),
          ("Module 3", ["staff_members", "face_embeddings", "attendance_logs"]),
          ("Module 4", ["concierge_settings", "kb_entries", "kb_passages", "conversations", "conversation_messages"]),
          ("Module 5", ["finance_settings", "ledger_entries", "ledger_history", "ledger_receipts"]),
          ("Module 6", ["fleet_vehicles", "fleet_places", "fleet_trips", "fleet_stops", "fleet_positions"])]
D.update({"bank_name": "Bank or wallet used by the company's side", "bank_charges": "Fee charged by the bank on a transfer",
 "replacement_cost": "Price of one piece, used for loss charges", "loss_charge": "Charge to the client for broken or lost items",
 "loss_charge_note": "What the loss charge covers"})
TYPE = {"uuid": "UUID", "text": "Text", "timestamp with time zone": "Timestamp", "boolean": "Boolean", "integer": "Integer",
        "numeric": "Numeric", "date": "Date", "time without time zone": "Time", "double precision": "Float", "bytea": "Binary",
        "jsonb": "JSON", "USER-DEFINED": "Vector", "real": "Float", "character varying": "Text"}

# Tables shown in full, with the sentence that introduces each one.
DETAIL = [
 ("companies", "is the root of multi-tenancy. Every other company table points to it, and its status decides whether the company's users can sign in."),
 ("users", "holds the accounts of a company's owner, managers, staff, drivers and accounts team, with the sign-in lock fields."),
 ("bookings", "is the main table of Module 1. It keeps each event with its client, date, venue, guests, price and status, and since Increment 3 the charge for broken or lost equipment."),
 ("inventory_items", "is the stock list of Module 2. Each item has a QR token, the quantity owned, an alert level and a replacement price."),
 ("staff_members", "is the workforce registry used by Module 3 and Module 5. It records the consent to face check-in and the daily wage."),
 ("attendance_logs", "stores every check-in and check-out, how it was verified and the face match and liveness scores."),
 ("conversations", "holds one WhatsApp conversation per client phone number for Module 4, with the details collected so far and the reason for any hand-off."),
 ("ledger_entries", "is the append-only ledger of Module 5. Each entry names a party, may be linked to an event and carries the anomaly score and its reasons."),
 ("fleet_trips", "holds the trips of Module 6, each with a vehicle, a driver, a start place and the planned and actual times."),
]
PURPOSE = {
 "platform_admins": "Accounts of the PULSE team who review companies",
 "clients": "Clients of a company, with phone and notes",
 "booking_history": "Every change made to a booking",
 "item_movements": "Items sent out, returned, broken or lost for an event",
 "face_embeddings": "SFace embeddings of a staff member's registered face",
 "concierge_settings": "WhatsApp number, secrets and reply settings",
 "kb_entries": "Menus, packages, terms and FAQs written by the company",
 "kb_passages": "Passages of the knowledge base with their 1,024-number vectors",
 "conversation_messages": "Messages of a conversation and their delivery state",
 "finance_settings": "The company's currency",
 "ledger_history": "Every change made to a ledger entry",
 "ledger_receipts": "Receipt photos, with what the reader found",
 "fleet_vehicles": "Vehicles with plate, capacity and usual driver",
 "fleet_places": "Depots, venues and suppliers with coordinates",
 "fleet_stops": "Stops of a trip with time windows and arrival times",
 "fleet_positions": "Positions sent by drivers' phones or trackers",
}

def esc(s):
    return s.replace("_", "\\_").replace("&", "\\&").replace("%", "\\%").replace("#", "\\#").replace("~", "\\textasciitilde{}")

def default(d):
    if not d: return "--"
    if "gen_random_uuid" in d: return "random"
    if d.startswith("now()"): return "now()"
    d = d.split("::")[0].strip("'")
    return esc(d[:14])

def length(fmt):
    if "(" in fmt:
        return fmt[fmt.index("(") + 1:fmt.index(")")].replace(",", ", ")
    return "--"

cols = OrderedDict()
for line in Path(sys.argv[1]).read_text().splitlines():
    t, c, ty, cl, npc, nsc, de, nu, fmt = line.split("|")
    cols.setdefault(t, []).append((c, TYPE.get(ty, ty), length(fmt), de, nu))
keys = OrderedDict()
for line in Path(sys.argv[2]).read_text().splitlines():
    t, kind, cs, ref = line.split("|")
    cs = ", ".join(dict.fromkeys(x.strip() for x in cs.split(",")))
    label = {"PRIMARY KEY": "Primary", "UNIQUE": "Unique"}.get(kind) or f"Foreign ({esc(ref)})"
    keys.setdefault(t, []).append((cs, label))
order = {"Primary": 0, "Unique": 1}

out = []
for t, intro in DETAIL:
    tt = esc(t)
    out.append(f"The \\texttt{{{tt}}} table (Table~\\ref{{tab:dd-{t.replace('_','-')}}}) {intro}\n")
    out.append(f"\\begin{{datatable}}{{\\texttt{{{tt}}} Table}}{{tab:dd-{t.replace('_','-')}}}\n")
    for c, ty, ln, de, nu in cols[t]:
        desc = TABLE_NOTES.get(t, {}).get(c) or D.get(c, "")
        out.append(f"\\tn{{{c}}} & {esc(desc)} & {ty} & {ln} & {default(de)} & {'Y' if nu == 'NO' else 'N'}\\\\ \\hline\n")
    out.append("\\end{datatable}\n")
    out.append(f"\\begin{{keytable}}{{Keys of the \\texttt{{{tt}}} Table}}{{tab:keys-{t.replace('_','-')}}}\n")
    for cs, label in sorted(keys[t], key=lambda k: order.get(k[1], 2)):
        out.append(f"\\tn{{{t}}} & \\tn{{{cs}}} & {label}\\\\ \\hline\n")
    out.append("\\end{keytable}\n\n")

shown = {t for t, _ in DETAIL}
out.append("Table~\\ref{tab:dd-others} lists the other tables. They follow the same rules, and their full definitions are in the migration files of the repository (\\texttt{backend/migrations/versions}).\n")
out.append("\\begin{othertable}{Other Tables}{tab:dd-others}\n")
for t in cols:
    if t in shown or t == "alembic_version": continue
    out.append(f"{esc(t)} & {esc(PURPOSE[t])} & {len(cols[t])}\\\\ \\hline\n")
out.append("\\end{othertable}\n")
missing = sorted({c for t, _ in DETAIL for c, *_ in cols[t] if c not in D})
assert not missing, missing
Path(__file__).resolve().parents[1].joinpath("chapters/ch5-tables.tex").write_text("".join(out))
print(sum(len(v) for v in cols.values()), "columns in", len(cols), "tables")
