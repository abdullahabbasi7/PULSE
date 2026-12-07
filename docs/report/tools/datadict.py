"""Writes chapters/ch5-tables.tex from a dump of information_schema.columns.

Usage: python3 -I tools/datadict.py /tmp/cols.txt
The dump has one line per column: table|column|type|length|default|nullable,
made with psql -At -F'|' on a database migrated to the latest heads.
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
TYPE = {"uuid": "UUID", "text": "Text", "timestamp with time zone": "Timestamp", "boolean": "Boolean", "integer": "Integer",
        "numeric": "Numeric", "date": "Date", "time without time zone": "Time", "double precision": "Float", "bytea": "Binary",
        "jsonb": "JSON", "USER-DEFINED": "Vector", "real": "Float"}

def esc(s):
    return s.replace("_", "\\_").replace("&", "\\&").replace("%", "\\%").replace("#", "\\#").replace("~", "\\textasciitilde{}")

def default(d):
    if not d: return "--"
    if "gen_random_uuid" in d: return "random"
    if d.startswith("now()"): return "now()"
    d = d.split("::")[0].strip("'")
    return esc(d[:14])

cols = OrderedDict()
for line in Path(sys.argv[1]).read_text().splitlines():
    t, c, ty, ln, de, nu = line.split("|")
    cols.setdefault(t, []).append((c, TYPE.get(ty, ty), de, nu))
out = []
for group, tables in GROUPS:
    out.append(f"\\subsection{{{group}}}\n")
    for t in tables:
        out.append(f"\\begin{{datatable}}{{Table \\texttt{{{esc(t)}}}}}{{tab:dd-{t.replace('_','-')}}}\n")
        for c, ty, de, nu in cols[t]:
            desc = TABLE_NOTES.get(t, {}).get(c) or D.get(c, "")
            out.append(f"{esc(c)} & {esc(desc)} & {ty} & {default(de)} & {'Y' if nu == 'NO' else 'N'}\\\\ \\hline\n")
        out.append("\\end{datatable}\n\n")
missing = sorted({c for t in cols for c, *_ in cols[t] if c not in D})
assert not missing, missing
Path(__file__).resolve().parents[1].joinpath("chapters/ch5-tables.tex").write_text("".join(out))
print(sum(len(v) for v in cols.values()), "columns in", len(cols), "tables")
