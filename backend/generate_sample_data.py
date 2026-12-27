"""
Generate a fully synthetic IT-helpdesk ticket dataset for demoing the app.

Every ticket, person, team, and note produced here is fictional and built from
generic templates -- no real organisation's data is used or derived.

Usage:
    python generate_sample_data.py                 # 300 rows -> data/tickets.xlsx
    python generate_sample_data.py --rows 1000 --seed 7
"""

import argparse
import random
from datetime import datetime, timedelta

import pandas as pd

import config

FIRST_NAMES = [
    "Avery", "Jordan", "Casey", "Riley", "Morgan", "Quinn", "Taylor", "Jamie",
    "Rowan", "Skyler", "Parker", "Reese", "Emerson", "Dakota", "Hayden", "Sage",
]
LAST_NAMES = [
    "Hale", "Moreno", "Okafor", "Lindqvist", "Patel", "Brennan", "Nakamura",
    "Duarte", "Fischer", "Kowalski", "Mensah", "Ortega", "Sato", "Whitaker",
]

GROUPS = {
    "service_desk": "Service Desk",
    "network": "Network Operations",
    "euc": "End User Computing",
    "iam": "Identity & Access",
    "collab": "Messaging & Collaboration",
    "apps": "Application Support",
    "dba": "Database Administration",
}

PRIORITIES = ["1 - Critical", "2 - High", "3 - Moderate", "4 - Low"]
PRIORITY_WEIGHTS = [0.05, 0.2, 0.5, 0.25]

APPS = ["the expense portal", "the HR self-service site", "the CRM", "the ticketing portal",
        "the reporting dashboard", "the timesheet app", "the inventory system", "the wiki"]
LOCATIONS = ["Building A, floor 3", "Building B, floor 1", "the downtown office",
             "the west campus", "remote (home office)"]
PRINTERS = ["PRN-2F-EAST", "PRN-3F-WEST", "PRN-LOBBY-01", "PRN-1F-COPY"]
LAPTOPS = ["Latitude 7440", "ThinkPad T14", "MacBook Pro 14", "EliteBook 840"]

# Each template: (group key, [short descriptions], description, close notes, [work-note steps])
TEMPLATES = [
    ("iam", ["Password reset request", "Locked out of account", "Account locked after failed logins"],
     "User {user} is locked out after too many failed sign-in attempts and cannot access email or {app}.",
     "Verified identity via callback, unlocked the AD account and issued a temporary password. User signed in successfully.",
     ["Called user to verify identity.", "Account unlocked in AD; temp password issued.", "User confirmed access restored."]),
    ("iam", ["MFA prompt not received", "Authenticator app not sending push", "MFA not working on new phone"],
     "User got a new phone and no longer receives MFA push notifications, blocking sign-in to {app}.",
     "Cleared old MFA registration and walked user through re-enrolling the authenticator app on the new device.",
     ["Confirmed old device registration still active.", "Reset MFA methods for user.", "User re-enrolled and test sign-in succeeded."]),
    ("iam", ["Need access to shared folder", "Request access to team drive", "Permission denied on project share"],
     "User requests read/write access to the Finance team share; currently receives 'Access denied'.",
     "Manager approval received; added user to the FIN-Share-RW security group. Access confirmed after re-login.",
     ["Requested manager approval.", "Approval received; group membership updated.", "Asked user to sign out/in; access confirmed."]),
    ("iam", ["SSO error when opening app", "Single sign-on loop", "SAML error on login"],
     "Opening {app} redirects back to the sign-in page in a loop. Error mentions an invalid SAML response.",
     "Identity provider certificate for the app had rotated; updated the SP metadata. SSO working for all users.",
     ["Reproduced loop in a private window.", "Found expired signing cert on the SAML app.", "Uploaded new metadata; verified with three users."]),
    ("network", ["VPN keeps disconnecting", "VPN drops every few minutes", "Unable to stay connected to VPN"],
     "User working {location} reports the VPN client disconnects every 5-10 minutes, interrupting calls and file transfers.",
     "Updated VPN client to the latest version and switched the profile to TCP. Connection stable for 2 hours of monitoring.",
     ["Collected VPN client logs.", "Client version outdated; pushed update.", "Changed transport to TCP; user reports stable connection."]),
    ("network", ["Cannot connect to Wi-Fi", "Corporate Wi-Fi not showing", "Wi-Fi authentication failing"],
     "Laptop cannot join the corporate wireless network at {location}; other users nearby are fine.",
     "Device certificate had expired. Renewed the machine certificate via MDM and reconnected to corporate Wi-Fi.",
     ["Checked RADIUS logs - cert validation failure.", "Forced certificate renewal from MDM.", "Device rejoined network."]),
    ("network", ["Slow network in conference room", "Network very slow on floor", "Intermittent packet loss"],
     "Multiple users at {location} report very slow network speeds and dropped video calls since this morning.",
     "Faulty uplink port on the floor access switch. Moved uplink to a spare port and opened RMA for the module.",
     ["Ran ping/traceroute from affected subnet.", "Identified CRC errors on switch uplink.", "Migrated uplink; speeds back to normal."]),
    ("network", ["Website blocked by proxy", "Vendor site blocked", "Need URL whitelisted"],
     "User cannot reach a vendor documentation site; browser shows the web filter block page.",
     "Site was miscategorised by the web filter. Submitted recategorisation and added a temporary allow rule.",
     ["Confirmed block reason in proxy logs.", "Security approved exception.", "Allow rule added; user confirmed access."]),
    ("euc", ["Laptop running very slow", "Computer extremely slow", "PC freezing frequently"],
     "User's {laptop} takes several minutes to boot and freezes when opening Office apps.",
     "Disk was 98% full and an outdated driver was causing high CPU. Cleared temp files, updated drivers, ran disk cleanup.",
     ["Remote session: disk at 98%.", "Removed temp files and old profiles.", "Updated chipset driver; performance normal."]),
    ("euc", ["Printer not printing", "Print jobs stuck in queue", "Cannot print to floor printer"],
     "Jobs sent to {printer} sit in the queue and never print. Other users report the same.",
     "Print spooler on the print server had hung. Restarted spooler service and cleared the stuck queue.",
     ["Checked print server queue - 40 stuck jobs.", "Restarted spooler service.", "Test page printed successfully."]),
    ("euc", ["Request new laptop", "Laptop replacement needed", "Hardware refresh request"],
     "User's laptop battery no longer holds a charge and the hinge is cracked. Requesting a replacement {laptop}.",
     "Imaged and shipped a replacement {laptop}. Old device collected and data migrated.",
     ["Confirmed device out of warranty.", "Replacement imaged and assigned.", "Data migrated; old asset returned."]),
    ("euc", ["Monitor not detected", "External display not working", "Docking station display issue"],
     "Second monitor is not detected when the laptop is connected to the docking station.",
     "Updated docking station firmware and display driver. Both external monitors now detected.",
     ["Tested with different cable - no change.", "Dock firmware out of date; updated.", "Both monitors detected."]),
    ("euc", ["Software install request", "Need software installed", "Install request for analytics tool"],
     "User needs a licensed data analysis tool installed for a new project.",
     "License assigned and application deployed through the software center.",
     ["Verified license availability.", "Approved by manager.", "Deployed via software center; user confirmed."]),
    ("collab", ["Outlook not syncing", "Emails not arriving in Outlook", "Outlook stuck on 'Updating folder'"],
     "Outlook has not received new email since yesterday, though webmail shows new messages.",
     "Corrupt OST file. Rebuilt the Outlook profile and allowed mailbox to resync.",
     ["Confirmed mail arriving in webmail.", "Created new Outlook profile.", "Resync complete; mail flowing."]),
    ("collab", ["Teams call audio not working", "No audio in Teams meetings", "Microphone not working in Teams"],
     "Others cannot hear the user in Teams meetings; mic works in other apps.",
     "Teams was set to a disabled audio device. Cleared Teams cache and reselected the headset in device settings.",
     ["Checked Teams device settings.", "Cleared Teams cache.", "Test call successful."]),
    ("collab", ["Shared mailbox access", "Need access to shared mailbox", "Shared inbox not showing"],
     "User needs send-as and full access to the support@ shared mailbox.",
     "Granted Full Access and Send As permissions; mailbox auto-mapped after Outlook restart.",
     ["Approval from mailbox owner received.", "Permissions granted.", "User confirmed mailbox visible."]),
    ("collab", ["Calendar invites not received", "Meeting invites missing", "Not getting calendar updates"],
     "User is not receiving meeting invites from external partners.",
     "Inbound rule was moving invites to a subfolder. Removed the rule and released quarantined messages.",
     ["Message trace shows delivery.", "Found client rule moving invites.", "Rule removed; invites appearing."]),
    ("apps", ["Error submitting expense report", "Expense portal error on submit", "Cannot submit expense"],
     "Submitting an expense report in {app} fails with 'Unexpected error, please try again'.",
     "Attachment exceeded upload size limit and the error was not handled. Advised user to compress the PDF; bug logged with vendor.",
     ["Reproduced with user's attachment.", "Identified 10MB attachment limit.", "Workaround provided; vendor ticket opened."]),
    ("apps", ["Report not loading", "Dashboard shows no data", "Reporting dashboard timeout"],
     "The weekly sales dashboard in {app} shows a spinner and then times out.",
     "Underlying dataset refresh had failed overnight. Re-ran refresh job; dashboard loads normally.",
     ["Checked refresh history - last run failed.", "Re-ran refresh job.", "Dashboard loading under 5 seconds."]),
    ("apps", ["Application crashes on launch", "App closes immediately", "Desktop app won't open"],
     "The desktop client for {app} crashes immediately after the splash screen.",
     "Corrupt local cache after a failed update. Removed the app's local data folder and reinstalled the client.",
     ["Event log shows .NET runtime error.", "Cleared local app data.", "Reinstalled; app launches."]),
    ("apps", ["PII visible in report export", "SSN shown unmasked in export", "Report exposing social security numbers"],
     "A CSV export from {app} shows full SSN values instead of masked values (last 4 only).",
     "Export template was missing the masking rule for the SSN field. Restored masking and purged generated exports.",
     ["Escalated as data-handling issue.", "Masking rule missing from export template.", "Fix deployed; old exports purged."]),
    ("apps", ["Timesheet won't save", "Unable to save timesheet", "Timesheet submission failing"],
     "Clicking Save on the weekly timesheet in {app} does nothing; changes are lost on refresh.",
     "User's browser was blocking a required script. Cleared browser cache and added the site to trusted sites.",
     ["Reproduced only in user's browser.", "Cleared cache and cookies.", "Timesheet saves correctly."]),
    ("dba", ["Database connection timeout", "App cannot connect to database", "SQL timeout errors"],
     "{app} is throwing intermittent database timeout errors for all users during peak hours.",
     "Long-running report query was causing blocking. Added a missing index and moved the report to the read replica.",
     ["Identified blocking session in monitoring.", "Added covering index.", "Report redirected to replica; timeouts resolved."]),
    ("dba", ["Restore deleted records", "Data accidentally deleted", "Need data restored from backup"],
     "A user accidentally deleted a batch of records in {app} and needs them restored.",
     "Restored the affected table rows from last night's backup to a staging DB and merged them back.",
     ["Confirmed deletion time from audit log.", "Restored backup to staging.", "Rows merged back; user verified."]),
    ("service_desk", ["How to set up email on phone", "Configure mobile email", "Add work email to iPhone"],
     "User asks for steps to set up work email on a new mobile phone.",
     "Sent mobile enrollment guide and walked the user through installing the managed mail app.",
     ["Shared knowledge article.", "Walked user through enrollment.", "Mail syncing on device."]),
    ("service_desk", ["New hire account setup", "Onboarding - create accounts", "Accounts for new employee"],
     "Please create accounts and equipment for a new hire starting Monday in the Marketing team.",
     "Created AD account, mailbox, and standard app access; laptop imaged and ready for pickup.",
     ["Created user account and mailbox.", "Assigned standard licences.", "Laptop imaged; welcome email sent."]),
]


def fake_name(rng: random.Random) -> str:
    return f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"


def fmt(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%d %H:%M:%S")


def make_ticket(i: int, rng: random.Random, start: datetime) -> dict:
    group_key, shorts, desc, close, steps = rng.choice(TEMPLATES)
    fill = {
        "user": fake_name(rng),
        "app": rng.choice(APPS),
        "location": rng.choice(LOCATIONS),
        "printer": rng.choice(PRINTERS),
        "laptop": rng.choice(LAPTOPS),
    }
    assignee = fake_name(rng)

    created = start + timedelta(minutes=rng.randint(0, 60 * 24 * 540))
    response = created + timedelta(minutes=rng.randint(5, 240))
    resolved = response + timedelta(hours=rng.randint(1, 96))
    updated = resolved + timedelta(hours=rng.randint(0, 72))

    notes, t = [], response
    for step in steps:
        t += timedelta(minutes=rng.randint(10, 300))
        notes.append(f"{fmt(t)} - {assignee} (Work notes)\n{step}")
    notes.reverse()  # newest first, like most ticketing tools

    return {
        config.COL_NUMBER: f"INC{10000 + i:07d}",
        config.COL_REFERENCE: f"REF{rng.randint(100000, 999999)}",
        config.COL_PRIORITY: rng.choices(PRIORITIES, PRIORITY_WEIGHTS)[0],
        config.COL_CREATED: fmt(created),
        config.COL_UPDATED: fmt(updated),
        config.COL_ASSIGNMENT_GROUP: GROUPS[group_key],
        config.COL_STATE: rng.choices(["Closed", "Resolved"], [0.7, 0.3])[0],
        config.COL_DESCRIPTION: desc.format(**fill),
        config.COL_SHORT_DESCRIPTION: rng.choice(shorts),
        config.COL_ASSIGNED: assignee,
        config.COL_CLOSE_NOTES: close.format(**fill),
        config.COL_RESOLVED: fmt(resolved),
        config.COL_RESPONSE_DATE: fmt(response),
        config.COL_COMMENTS_WORK_NOTES: "\n".join(notes),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--rows", type=int, default=300)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--output", default=str(config.RAW_EXCEL_PATH))
    args = parser.parse_args()

    rng = random.Random(args.seed)
    start = datetime(2024, 1, 1, 8, 0, 0)
    rows = [make_ticket(i, rng, start) for i in range(args.rows)]

    config.DATA_DIR.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_excel(args.output, index=False)
    print(f"Wrote {len(rows)} synthetic tickets -> {args.output}")


if __name__ == "__main__":
    main()
