"""Writes chapters/ch4-usecases.tex from the use-case list below."""
from pathlib import Path

UC = [
 ("UC01", "Request Company Workspace", "Owner (of a new company)", "Primary", "FR1, FR2",
  "A catering or event company asks for a PULSE workspace and creates its owner account.",
  ["The owner opens the sign-up page.", "The owner enters the company name, city and office phone, and their own name, email, mobile number and password.",
   "The form shows the password rules as the owner types and can suggest a strong password.",
   "The system checks every field, stores the mobile number in international format and hashes the password.",
   "The system creates the company in the pending state with its owner account and shows that the request is awaiting review."],
  ["If the email or mobile number is already registered, the system says so and keeps the other fields.", "If the password breaks a rule, the system names the rule."],
  ["The company is not yet registered."], ["A pending company and its owner account exist.", "Nobody can sign in to the workspace until it is approved."],
  ["The database is unreachable while saving; nothing is stored and the owner is asked to try again."]),
 ("UC02", "Review Company Request", "Platform administrator", "Primary", "FR3, FR4, FR5",
  "A member of the PULSE team approves, rejects, suspends or reactivates a company in the platform console.",
  ["The administrator signs in to the platform console with an administrator account.", "The console lists companies with their status and owner details.",
   "The administrator opens a pending company and chooses approve.", "The system sets the company to active and records the administrator, the time and the decision."],
  ["The administrator rejects the request with a reason, which the owner sees on the next sign-in attempt.", "The administrator suspends an active company with a reason; its users lose access at their next request.", "The administrator reactivates a suspended company."],
  ["The administrator has an active administrator account."], ["The company's status and the review record are updated."],
  ["A company token is used on a console route; the request is refused."]),
 ("UC03", "Sign In", "Owner, manager, staff, driver, accounts", "Primary", "FR7, FR8, FR11, FR12",
  "A user of an approved company signs in with their email or mobile number.",
  ["The user enters their email address or mobile number and password.", "The system finds the account, checks that it is active and not locked, and checks the password against its scrypt hash.",
   "The system checks that the company is active.", "The system returns a short-lived access token and a refresh token and opens the dashboard for the user's role."],
  ["Wrong credentials: the system shows one message that does not reveal whether the account exists and counts the failure.", "Fifth wrong password in a row: the account is locked for 15 minutes and the user is told how long the lock lasts.", "Company pending, rejected or suspended: the system explains the company's status."],
  ["The user has an account in an approved company."], ["The user is signed in and sees only the modules allowed for their role."],
  ["The access token expires during use; it is renewed with the refresh token, and the user is signed out if renewal fails."]),
 ("UC04", "Manage Team Members", "Owner, manager", "Primary", "FR14--FR17",
  "The owner or a manager adds a team member, resets a password or changes a role.",
  ["The user opens the Team page.", "The user adds a member with a name, email, optional mobile number, role and temporary password.", "The system checks the password policy and that the email and mobile number are not already registered.", "The system creates the account in the same company."],
  ["A manager tries to add an owner; the system refuses.", "The user resets a member's password; the system also unlocks the account and ends the member's other sessions.", "The owner changes a role or deactivates an account other than their own."],
  ["The user is signed in as owner or manager."], ["The team list shows the change."], ["The email is already registered; the system says so."]),
 ("UC05", "Create Booking from a Client Message", "Manager, owner", "Primary", "FR20--FR25",
  "The manager pastes a client's message, checks the details the inquiry reader found and saves a booking.",
  ["The manager opens New booking and pastes the client's message.", "The inquiry reader returns the event type with its confidence and the date, time, guest count, venue, dishes and phone it found.",
   "The system highlights these in the message and fills them into the form, marking each filled field.", "The manager picks or adds the client and corrects any field.",
   "The system checks for a clash at the same venue and time.", "The manager saves; the booking starts in the inquiry state and its history records the creation."],
  ["A clash is found; the system warns the manager, who may change the time or venue or save anyway.", "The reader finds nothing; the manager fills the form by hand."],
  ["The manager is signed in."], ["A booking in the inquiry state with the original message is stored."], ["The reader's model is still loading; the form stays usable by hand."]),
 ("UC06", "Update Event Progress", "Staff, manager", "Primary", "FR27, FR28",
  "Staff at the venue move an event along the live board from their phones.",
  ["The user opens the live board for today.", "The user taps the next progress step of an event (dispatched, setup, serving, wind-up, done).", "The system records the step, and the board on every other screen shows it within 30 seconds."],
  ["Leaving scheduled sets the booking to in progress; reaching done sets it to completed."], ["The booking is confirmed for today."],
  ["The event shows its new progress, and the booking history records the change."], ["The phone is offline; the step is not saved and the user is told."]),
 ("UC07", "Send Out and Return Equipment by QR", "Staff, manager", "Primary", "FR31--FR33",
  "Warehouse staff scan items out to an event and back in after it.",
  ["The user opens Scan and points the phone camera at an item's QR label.", "The system shows the item and its available quantity.", "The user picks the booking, enters the quantity and confirms.", "The system records the movement against the booking and the user."],
  ["Return: the user records good, broken and lost pieces; broken and lost pieces leave the stock.", "The quantity is more than is available; the system refuses it."],
  ["The item has a QR label and the booking exists."], ["Stock and the event's reconciliation are updated."], ["The label cannot be read; the user picks the item from the list instead."]),
 ("UC08", "Predict Equipment for an Event", "Manager, owner", "Secondary", "FR35",
  "The manager asks how much of each kind of equipment an event needs.",
  ["The manager opens Predict and picks a booking, or enters guest count, event type, service style and menu.", "The predictor returns a quantity for each category.", "The system shows each prediction next to the rule of thumb, the stock available and any shortfall."],
  ["No model is saved yet; it is trained once and then used."], ["The manager is signed in."], ["The manager sees what to send and what is short."], ["None beyond a server error, shown as a message."]),
 ("UC09", "Register a Staff Face", "Manager, owner", "Primary", "FR36, FR37, FR43",
  "The manager registers a consenting staff member's face for check-in.",
  ["The manager opens the staff member's profile, which shows that consent is recorded.", "The camera opens and asks for four poses in turn: front, chin up, left and right.", "Each pose is accepted only when the landmarks show the person holding it.",
   "The system checks face size, lighting and sharpness, computes an SFace embedding for each photo and checks that the photos show one person.", "The system checks that the face is not already registered to someone else and stores the embeddings."],
  ["Consent is not recorded; registration is refused.", "The face matches another staff member; the system names that person and refuses."],
  ["The staff profile exists with consent recorded."], ["The staff member can check in by face. No photograph is kept."], ["A photo is too dark or blurred; the system says which photo and why."]),
 ("UC10", "Check In or Out by Face", "Staff", "Primary", "FR38, FR39, FR41",
  "A staff member checks in or out at any venue using a phone or laptop camera.",
  ["The kiosk screen asks the person to look at the camera and then turn their head.", "The browser sends between three and twelve frames.", "The system checks liveness from how the nose moves against the eyes.",
   "The system takes the most frontal frame, computes its embedding and finds the best match among the company's registered staff.", "The system checks that the same person turned their head and records the check-in with the match and liveness scores."],
  ["Liveness fails (a photo or screen); the check is refused.", "No match passes the threshold; the person is asked to try again or see a manager.", "The person already checked in today, or checks out without checking in; the system says so."],
  ["The staff member's face is registered."], ["An attendance log with method face is stored."], ["The camera is not available; a manager marks attendance by hand with a reason (FR40)."]),
 ("UC11", "Ask the Concierge on WhatsApp", "Client; WhatsApp Cloud API", "Primary", "FR44.2--FR44.10",
  "A client sends a message to the company's WhatsApp number and gets an answer from the company's own information.",
  ["WhatsApp delivers the message to the company's webhook address.", "The system checks the signature, drops a repeated delivery and finds or creates the conversation for the client's number.",
   "The system detects the language and the intent and extracts any event details.", "For a question, the system retrieves the closest passages from the company's knowledge base and builds the reply from them.",
   "The system sends the reply through the WhatsApp Cloud API in the client's language and stores both messages."],
  ["The client asks for the missing event details; the system asks for whichever of event type, date and guest count is still missing.", "No passage is close enough, the client asks for a person or complains, or the details are complete: the system hands the conversation to staff and tells the client."],
  ["The company is active, the concierge is switched on and its number is connected."], ["The conversation and messages are stored with their analysis."], ["The signature is invalid; the request is refused. Sending fails; the message is stored with the error."]),
 ("UC12", "Handle a Conversation in the Inbox", "Staff, manager, owner", "Primary", "FR44.11--FR44.13",
  "A staff member takes over a waiting conversation and, if the client is ready, turns it into a booking.",
  ["The user opens the inbox filtered to waiting conversations.", "The user reads the history with the language, intent and sources shown for each client message.", "The user replies; the conversation moves to staff and the assistant stops replying.",
   "A manager reviews the collected details and creates a booking in the inquiry state, linked to the conversation."],
  ["The user hands the conversation back to the assistant or closes it."], ["The user is signed in as owner, manager or staff."], ["Staff messages are sent and stored with the sender's name; a booking may exist."], ["The client has sent STOP; the system does not send automatic replies."]),
 ("UC13", "Manage the Knowledge Base", "Owner, manager", "Secondary", "FR44.6, FR44.14",
  "The owner or a manager keeps the menus, packages, terms and FAQs the concierge answers from.",
  ["The user adds or edits an entry with a kind, title and body.", "The system splits it into passages, computes a vector for each and indexes them.", "The user tries a question in the simulator and sees the reply and the passages used."],
  ["The user switches an entry off or deletes it; it is no longer searched."], ["The user is signed in as owner or manager."], ["The entry is searchable only within the company."], ["None beyond validation messages."]),
 ("UC14", "Record a Ledger Entry from a Receipt", "Accounts, owner, manager", "Primary", "FR45.1--FR45.7, FR45.11--FR45.16",
  "Accounts staff photograph a bill and save it as a ledger entry.",
  ["The user takes or uploads a photo of the receipt.", "The receipt reader returns the suggested total, date, supplier, currency and type.", "The user checks the suggestions, picks the event and person or party, and saves.",
   "The system stores the entry and the re-encoded receipt image, scores the entry against the company's history and records the history."],
  ["The reader cannot read the photo; the user types the amounts.", "The score passes the threshold or the entry looks like a duplicate; the entry is flagged with plain reasons."],
  ["The company's currency is set."], ["A posted entry exists, with its receipt and anomaly result."], ["The image is larger than 6 MB; it is refused."]),
 ("UC15", "Submit and Approve an Expense Claim", "Staff or driver; accounts, owner or manager", "Primary", "FR45.8--FR45.10",
  "A staff member claims fuel or petty cash with a receipt, and accounts approve or reject it.",
  ["The staff member opens My claims, photographs the receipt, enters the amount and event, and submits.", "The claim is stored as pending and is left out of totals.", "An accounts user opens Claims, checks the receipt and approves it.", "The entry becomes posted and its history records the approval."],
  ["The reviewer rejects the claim with a note.", "A reviewer tries to approve their own claim; the system refuses."], ["The claimant is signed in."], ["The claim is posted or rejected."], ["None beyond validation messages."]),
 ("UC16", "Review Flagged Entries", "Accounts, owner, manager", "Secondary", "FR45.17",
  "Accounts staff check the entries that the anomaly detector flagged.",
  ["The user opens Flags and sees each entry with its score and reasons.", "The user opens the entry and its receipt.", "The user marks the flag as cleared or confirmed, with a note."],
  [], ["At least one entry is flagged."], ["The flag's review is stored in the entry's history; the entry itself is unchanged."], ["None."]),
 ("UC17", "Plan the Day's Routes", "Manager, owner", "Primary", "FR46.16",
  "The manager asks for the best routes for a day's deliveries and approves them.",
  ["The manager picks a date, the depot, the vehicles available and the stops with their time windows, service times and loads.", "The route planner assigns stops to vehicles and orders them within a three-second limit.",
   "The system shows each route with its times next to a first-come plan, and lists any stop it could not fit.", "The manager approves, and the system creates the trips."],
  ["The manager discards the plan; nothing changes."], ["Vehicles and places are registered."], ["Planned trips exist for the day."], ["No feasible route exists for a stop; the stop is listed as unfitted."]),
 ("UC18", "Drive a Trip and Share Location", "Driver", "Primary", "FR46.5--FR46.11",
  "The driver follows a trip on the phone and shares the vehicle's position while driving.",
  ["The driver opens My trips and starts the trip.", "The driver taps Share my location; the browser sends the GPS position over a WebSocket every 10 seconds or 25 metres.", "The screen shows the next stop with its time window, arrival estimate and a button for directions.",
   "Within 150 metres of the stop the system marks the arrival; the driver marks the stop done.", "After the last stop the trip ends."],
  ["The WebSocket drops; positions are sent over the REST API.", "The driver skips a stop with a reason."], ["The trip is planned for this driver."], ["The trip is completed with the actual times and the path driven."], ["The vehicle or driver is already on another running trip; the start is refused."]),
 ("UC19", "Watch the Live Fleet Map", "Manager, owner", "Secondary", "FR46.12--FR46.15",
  "The manager follows all vehicles on a live map and acts on alerts.",
  ["The manager opens the live map.", "The system shows each vehicle's last position, driver, speed, trip and next stop with its arrival estimate.", "New positions and alerts arrive over a WebSocket within two seconds.", "The manager opens a finished trip to replay its path."],
  ["The WebSocket is not available; the map polls every 15 seconds."], ["The manager is signed in as owner or manager."], ["Nothing is changed."], ["A vehicle sends no position for 5 minutes; a lost-signal alert is shown."]),
]

def esc(s):
    return s.replace("&", "\\&").replace("%", "\\%").replace("#", "\\#")

def items(xs):
    if not xs:
        return " None.\n\n"
    if len(xs) == 1:
        return f" {esc(xs[0])}\n\n"
    return "\n\\begin{enumerate}[nosep]\n" + "".join(f"  \\item {esc(x)}\n" for x in xs) + "\\end{enumerate}\n"

FULL = {"UC01", "UC03", "UC05", "UC07", "UC10", "UC11", "UC14", "UC17"}  # described in full; the rest are named in the diagrams
out = []
for uid, title, actors, kind, frs, brief, basic, alt, pre, post, exc in UC:
    if uid not in FULL:
        continue
    out.append(f"\\subsection{{{uid}: {esc(title)}}}\\label{{uc:{uid.lower()}}}\n")
    out.append(f"\\textbf{{Actors:}} {esc(actors)}. \\textbf{{Type:}} {kind}. \\textbf{{Requirements:}} {frs}.\\\\\n")
    out.append(f"\\textbf{{Brief Description:}} {esc(brief)}\n\n\\textbf{{Basic Flow:}}{items(basic)}")
    out.append(f"\\textbf{{Alternative Flow:}}{items(alt)}\\textbf{{Pre-condition:}}{items(pre)}")
    out.append(f"\\textbf{{Post-condition:}}{items(post)}\\textbf{{Exceptional Scenarios:}}{items(exc)}\n")
Path(__file__).resolve().parents[1].joinpath("chapters/ch4-ucdesc.tex").write_text("".join(out))
print(len(FULL), "use cases described")
