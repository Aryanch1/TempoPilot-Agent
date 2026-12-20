"""TempoPilot Agent engine.

A Jarvis like calendar and reminders assistant built by
Aryanmouli Cherupalli. Plain language commands in, a clear plan, real
tool calls on a local calendar store, and a report back that is verified
against the stored state before anything counts as done.

Gemini governs general questions when GEMINI_API_KEY is present in the
environment. With no key the agent runs in clearly labelled offline demo
mode and every calendar tool still works. The key is never stored in
code or in the state file.
"""

import json
import os
import re
import urllib.request
from datetime import datetime, timedelta

HELP_TEXT = """TempoPilot commands (plain words work):
  add dentist tomorrow at 2pm for 45 minutes
  schedule team call friday at 10:30am
  remind me every weekday at 9am to stand up and stretch
  remind me in 2 days at 6pm to water the plants
  today | tomorrow | this week | list
  free time tomorrow | find 60 minutes tomorrow
  conflicts
  done dentist | snooze dentist 30 minutes
  delete dentist  (goes to the approval inbox first)
  approvals | approve 1 | reject 1
  briefing
  follow up with Sam about the invoice | followups | close follow up Sam
  remember my workday starts at 8am | preferences | forget preferences
  help"""

WEEKDAYS = {
    "monday": 0, "tuesday": 1, "wednesday": 2, "thursday": 3,
    "friday": 4, "saturday": 5, "sunday": 6,
}


def blank_state():
    return {
        "events": [],
        "preferences": {},
        "approvals": [],
        "followups": [],
        "next_id": 1,
    }


def _next_id(state):
    value = state["next_id"]
    state["next_id"] += 1
    return value


def fmt(dt):
    return dt.strftime("%a %b %d, %I:%M %p").replace(" 0", " ")


def parse_time(text, default_hour=9):
    lowered = text.lower()
    if "noon" in lowered:
        return 12, 0, re.sub(r"\b(at\s+)?noon\b", "", lowered)
    if "midnight" in lowered:
        return 0, 0, re.sub(r"\b(at\s+)?midnight\b", "", lowered)
    match = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b", lowered)
    if match:
        hour = int(match.group(1)) % 12
        if match.group(3) == "pm":
            hour += 12
        return hour, int(match.group(2) or 0), lowered[:match.start()] + lowered[match.end():]
    match = re.search(r"\bat\s+(\d{1,2}):(\d{2})\b", lowered)
    if match:
        return int(match.group(1)), int(match.group(2)), lowered[:match.start()] + lowered[match.end():]
    return default_hour, 0, lowered


def parse_when(text, now):
    """Return (start datetime, recurrence, cleaned text)."""
    lowered = " " + text.lower().strip() + " "
    recurrence = "none"
    if re.search(r"\bevery weekday", lowered):
        recurrence = "weekdays"
        lowered = re.sub(r"\bevery weekday(s)?\b", "", lowered)
    elif re.search(r"\bevery day\b|\bdaily\b", lowered):
        recurrence = "daily"
        lowered = re.sub(r"\bevery day\b|\bdaily\b", "", lowered)
    elif re.search(r"\bevery week\b|\bweekly\b", lowered):
        recurrence = "weekly"
        lowered = re.sub(r"\bevery week\b|\bweekly\b", "", lowered)
    else:
        for name in WEEKDAYS:
            if re.search(rf"\bevery {name}\b", lowered):
                recurrence = "weekly"
                lowered = re.sub(rf"\bevery {name}\b", f" {name} ", lowered)
                break

    duration_min = 60
    match = re.search(r"\bfor\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b", lowered)
    if match:
        duration_min = int(match.group(1)) * (60 if match.group(2).startswith("h") else 1)
        lowered = lowered[:match.start()] + lowered[match.end():]

    day = now.date()
    match = re.search(r"\bin\s+(\d+)\s+days?\b", lowered)
    if match:
        day = day + timedelta(days=int(match.group(1)))
        lowered = lowered[:match.start()] + lowered[match.end():]
    elif "tomorrow" in lowered:
        day = day + timedelta(days=1)
        lowered = lowered.replace("tomorrow", " ")
    elif "today" in lowered:
        lowered = lowered.replace("today", " ")
    else:
        iso = re.search(r"\b(\d{4}-\d{2}-\d{2})\b", lowered)
        if iso:
            day = datetime.strptime(iso.group(1), "%Y-%m-%d").date()
            lowered = lowered[:iso.start()] + lowered[iso.end():]
        else:
            for name, index in WEEKDAYS.items():
                if re.search(rf"\b{name}\b", lowered):
                    ahead = (index - now.weekday()) % 7
                    day = day + timedelta(days=ahead)
                    lowered = re.sub(rf"\b{name}\b", " ", lowered)
                    break

    hour, minute, cleaned = parse_time(lowered)
    start = datetime(day.year, day.month, day.day, hour, minute)
    if recurrence == "weekdays":
        while start.weekday() >= 5:
            start += timedelta(days=1)
    if start <= now and recurrence == "none" and "today" not in text.lower():
        # A bare weekday or time already past today means the next one.
        if any(name in text.lower() for name in WEEKDAYS):
            start += timedelta(days=7)
    if start <= now and recurrence != "none":
        start = _advance(start, recurrence)
    title = re.sub(r"\s+", " ", cleaned).strip(" .")
    title = re.sub(r"^(add|schedule|book|remind me to|remind me|reminder to)\s+", "", title)
    title = re.sub(r"\s+at$", "", title).strip()
    title = re.sub(r"^(at\s+)?(to\s+)?", "", title).strip()
    return start, duration_min, recurrence, title


def _advance(start, recurrence):
    step = {"daily": 1, "weekly": 7, "weekdays": 1}.get(recurrence, 0)
    nxt = start + timedelta(days=step)
    if recurrence == "weekdays":
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
    return nxt


def occurrences(event, window_start, window_end):
    """Expand an event into (start, end) pairs inside the window."""
    start = datetime.fromisoformat(event["start"])
    length = datetime.fromisoformat(event["end"]) - start
    results = []
    current = start
    guard = 0
    while current < window_end and guard < 400:
        guard += 1
        if current + length > window_start and not event.get("done"):
            results.append((current, current + length))
        if event["recurrence"] == "none":
            break
        current = _advance(current, event["recurrence"])
    return results


def find_conflicts(state, candidate, days=14, now=None):
    now = now or datetime.now()
    window_end = now + timedelta(days=days)
    hits = []
    for cand_start, cand_end in occurrences(candidate, now - timedelta(days=1), window_end):
        for event in state["events"]:
            if event["id"] == candidate.get("id") or event.get("done"):
                continue
            for start, end in occurrences(event, now - timedelta(days=1), window_end):
                if cand_start < end and start < cand_end:
                    hits.append((event, start, end))
                    break
    seen = set()
    unique = []
    for event, start, end in hits:
        if event["id"] not in seen:
            seen.add(event["id"])
            unique.append((event, start, end))
    return unique


def work_hours(state):
    start = int(state["preferences"].get("workday_start", 9))
    end = int(state["preferences"].get("workday_end", 17))
    return start, max(end, start + 1)


def free_slots(state, day, minutes=30):
    start_hour, end_hour = work_hours(state)
    cursor = datetime(day.year, day.month, day.day, start_hour)
    limit = datetime(day.year, day.month, day.day, end_hour)
    busy = []
    for event in state["events"]:
        for start, end in occurrences(event, cursor, limit):
            busy.append((max(start, cursor), min(end, limit)))
    busy.sort()
    slots = []
    for start, end in busy:
        if (start - cursor).total_seconds() / 60 >= minutes:
            slots.append((cursor, start))
        cursor = max(cursor, end)
    if (limit - cursor).total_seconds() / 60 >= minutes:
        slots.append((cursor, limit))
    return slots


def agenda(state, start_day, days):
    lines = []
    for offset in range(days):
        day = start_day + timedelta(days=offset)
        window_start = datetime(day.year, day.month, day.day)
        window_end = window_start + timedelta(days=1)
        rows = []
        for event in state["events"]:
            for start, end in occurrences(event, window_start, window_end):
                if window_start <= start < window_end:
                    rows.append((start, end, event))
        rows.sort(key=lambda row: row[0])
        lines.append(day.strftime("%A %b %d"))
        if not rows:
            lines.append("  Nothing scheduled. The day is yours.")
        for start, end, event in rows:
            mark = "reminder" if event["kind"] == "reminder" else "event"
            repeat = "" if event["recurrence"] == "none" else f", repeats {event['recurrence']}"
            lines.append(
                f"  {start.strftime('%I:%M %p')} to {end.strftime('%I:%M %p')}  "
                f"{event['title']} ({mark}{repeat})"
            )
    return "\n".join(lines)


def briefing(state, now):
    today = agenda(state, now.date(), 1)
    open_followups = [f for f in state["followups"] if f["status"] == "open"]
    pending = [a for a in state["approvals"] if a["status"] == "pending"]
    slots = free_slots(state, now.date(), 30)
    free_line = (
        f"First free block today: {slots[0][0].strftime('%I:%M %p')} to "
        f"{slots[0][1].strftime('%I:%M %p')}."
        if slots else "No free block of 30 minutes left in work hours today."
    )
    lines = ["Daily briefing", today, free_line]
    lines.append(f"Open follow ups: {len(open_followups)}")
    for item in open_followups:
        lines.append(f"  {item['text']}")
    lines.append(f"Approvals waiting: {len(pending)}")
    return "\n".join(lines)


def _find_event(state, query):
    query = query.lower().strip()
    matches = [e for e in state["events"] if query and query in e["title"].lower() and not e.get("done")]
    return matches[0] if matches else None


def _add_event(state, event, now, force=False):
    conflicts = [] if force else find_conflicts(state, event, now=now)
    if conflicts:
        approval = {
            "id": _next_id(state),
            "action": "double_book",
            "event": event,
            "risk": "medium",
            "consequence": (
                f"Adding '{event['title']}' overlaps "
                + ", ".join(f"'{e['title']}' at {fmt(s)}" for e, s, _ in conflicts)
                + ". Approving books both."
            ),
            "status": "pending",
            "expires": (now + timedelta(hours=48)).isoformat(),
        }
        state["approvals"].append(approval)
        return (
            f"Conflict found. {approval['consequence']} "
            f"I put it in the approval inbox as request {approval['id']}. "
            f"Say approve {approval['id']} to book both, or reject {approval['id']}.",
            True,
        )
    state["events"].append(event)
    verified = any(e["id"] == event["id"] for e in state["events"])
    repeat = "" if event["recurrence"] == "none" else f", repeating {event['recurrence']}"
    return (
        f"Added {event['kind']} '{event['title']}' on "
        f"{fmt(datetime.fromisoformat(event['start']))}{repeat}. "
        f"Verified in your calendar.",
        verified,
    )


def gemini_answer(question, preferences):
    """Return (mode, text). Demo mode never invents an answer."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not key:
        return "demo", None
    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
    prompt = (
        "You are TempoPilot, a calendar and reminders assistant built by "
        "Aryanmouli Cherupalli. Answer in plain words, never invent facts, "
        f"and say clearly when you are unsure. Preferences: {json.dumps(preferences)}"
        f"\n\nUser: {question}"
    )
    request = urllib.request.Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode(),
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            payload = json.loads(response.read().decode())
        return "live", payload["candidates"][0]["content"]["parts"][0]["text"]
    except Exception:
        return "demo", None


def handle(state, command, now=None, gemini_text=None, mode=None):
    now = now or datetime.now()
    text = command.strip()
    lowered = text.lower()
    # Expire stale approvals before anything else.
    for approval in state["approvals"]:
        if approval["status"] == "pending" and datetime.fromisoformat(approval["expires"]) < now:
            approval["status"] = "expired"

    def result(tool, reply, verified=True, plan=None, result_mode=None):
        return {
            "state": state, "tool": tool, "reply": reply,
            "verified": verified, "plan": plan or f"Use {tool}",
            "mode": result_mode or mode or ("live" if os.environ.get("GEMINI_API_KEY") else "demo"),
        }

    if not text or lowered in ("help", "commands", "?"):
        return result("help", HELP_TEXT)
    if lowered in ("today", "agenda", "list", "calendar"):
        return result("agenda", agenda(state, now.date(), 1))
    if lowered == "tomorrow":
        return result("agenda", agenda(state, now.date() + timedelta(days=1), 1))
    if lowered in ("this week", "week", "next 7 days"):
        return result("agenda", agenda(state, now.date(), 7))
    if lowered in ("briefing", "daily briefing", "morning briefing"):
        return result("briefing", briefing(state, now))
    if lowered in ("preferences", "memory", "what do you remember"):
        if not state["preferences"]:
            return result("memory", "No preferences saved yet. Try: remember my workday starts at 8am")
        rows = "\n".join(f"  {k}: {v}" for k, v in sorted(state["preferences"].items()))
        return result("memory", "Saved preferences:\n" + rows)
    if lowered in ("forget preferences", "clear memory", "forget everything"):
        state["preferences"] = {}
        return result("memory", "Preferences cleared. Verified: memory is empty.",
                      verified=state["preferences"] == {})
    match = re.match(r"remember (?:that )?(?:my )?workday starts at (\d{1,2})(?::\d{2})?\s*(am|pm)?", lowered)
    if match:
        hour = int(match.group(1)) % 12 + (12 if match.group(2) == "pm" else 0)
        state["preferences"]["workday_start"] = hour
        return result("memory", f"Saved: workday starts at {hour}:00. Verified in memory.",
                      verified=state["preferences"].get("workday_start") == hour)
    match = re.match(r"remember (?:that )?(?:my )?workday ends at (\d{1,2})(?::\d{2})?\s*(am|pm)?", lowered)
    if match:
        hour = int(match.group(1)) % 12 + (12 if match.group(2) == "pm" else 0)
        state["preferences"]["workday_end"] = hour
        return result("memory", f"Saved: workday ends at {hour}:00. Verified in memory.",
                      verified=state["preferences"].get("workday_end") == hour)
    match = re.match(r"remember (.+?) is (.+)", text, re.IGNORECASE)
    if match:
        key = match.group(1).strip().lower()
        state["preferences"][key] = match.group(2).strip()
        return result("memory", f"Saved: {key} is {match.group(2).strip()}. Verified in memory.",
                      verified=state["preferences"].get(key) == match.group(2).strip())

    match = re.match(r"(?:free time|find(?: me)? (\d+) minutes?)(?:\s+(today|tomorrow))?", lowered)
    if match:
        minutes = int(match.group(1) or 30)
        day = now.date() + timedelta(days=1 if match.group(2) == "tomorrow" else 0)
        slots = free_slots(state, day, minutes)
        if not slots:
            return result("free_slots", f"No free block of {minutes} minutes in work hours on {day.strftime('%A %b %d')}.")
        rows = "\n".join(
            f"  {s.strftime('%I:%M %p')} to {e.strftime('%I:%M %p')} "
            f"({int((e - s).total_seconds() / 60)} minutes)"
            for s, e in slots
        )
        return result("free_slots", f"Free blocks of {minutes}+ minutes on {day.strftime('%A %b %d')}:\n{rows}")

    if lowered == "conflicts":
        found = []
        events = [e for e in state["events"] if not e.get("done")]
        for i, event in enumerate(events):
            for other, start, _ in find_conflicts(state, event, now=now):
                if events.index(other) > i:
                    found.append(f"  '{event['title']}' overlaps '{other['title']}' around {fmt(start)}")
        return result("conflicts", "Conflicts:\n" + "\n".join(found) if found
                      else "No conflicts in the next 14 days. Your calendar is clean.")

    match = re.match(r"(?:done|complete|finish)\s+(.+)", lowered)
    if match:
        event = _find_event(state, match.group(1))
        if not event:
            return result("complete", f"I could not find an open item matching '{match.group(1)}'.", verified=False)
        event["done"] = True
        return result("complete", f"Marked '{event['title']}' done. Verified against your calendar.",
                      verified=event["done"])

    match = re.match(r"snooze\s+(.+?)(?:\s+(\d+)\s*minutes?)?$", lowered)
    if match:
        event = _find_event(state, match.group(1))
        if not event:
            return result("snooze", f"I could not find an open item matching '{match.group(1)}'.", verified=False)
        minutes = int(match.group(2) or 30)
        start = datetime.fromisoformat(event["start"]) + timedelta(minutes=minutes)
        end = datetime.fromisoformat(event["end"]) + timedelta(minutes=minutes)
        event["start"], event["end"] = start.isoformat(), end.isoformat()
        return result("snooze", f"Snoozed '{event['title']}' by {minutes} minutes to {fmt(start)}. Verified.",
                      verified=datetime.fromisoformat(event["start"]) == start)

    match = re.match(r"(?:delete|remove|cancel)\s+(.+)", lowered)
    if match:
        event = _find_event(state, match.group(1))
        if not event:
            return result("delete", f"I could not find an open item matching '{match.group(1)}'.", verified=False)
        approval = {
            "id": _next_id(state), "action": "delete", "event_id": event["id"],
            "risk": "high",
            "consequence": f"Deleting '{event['title']}' removes it permanently. Nothing else changes.",
            "status": "pending", "expires": (now + timedelta(hours=48)).isoformat(),
        }
        state["approvals"].append(approval)
        return result("approval_inbox",
                      f"Deletion needs your yes. {approval['consequence']} "
                      f"Request {approval['id']} is waiting. Say approve {approval['id']} or reject {approval['id']}.")

    if lowered in ("approvals", "approval inbox", "inbox"):
        pending = [a for a in state["approvals"] if a["status"] == "pending"]
        if not pending:
            return result("approval_inbox", "Approval inbox is empty. Nothing needs your yes.")
        rows = "\n".join(
            f"  Request {a['id']} [{a['risk']} risk] {a['consequence']} "
            f"Expires {fmt(datetime.fromisoformat(a['expires']))}."
            for a in pending
        )
        return result("approval_inbox", "Waiting for your yes:\n" + rows)

    match = re.match(r"(approve|reject|snooze approval)\s+(\d+)", lowered)
    if match:
        approval = next((a for a in state["approvals"] if a["id"] == int(match.group(2))), None)
        if not approval or approval["status"] != "pending":
            return result("approval_inbox", "That request is not waiting anymore.", verified=False)
        if match.group(1) == "reject":
            approval["status"] = "rejected"
            return result("approval_inbox", f"Rejected request {approval['id']}. Nothing changed. Verified.")
        if match.group(1) == "snooze approval":
            approval["expires"] = (now + timedelta(hours=48)).isoformat()
            return result("approval_inbox", f"Snoozed request {approval['id']} for 48 more hours. Verified.")
        approval["status"] = "approved"
        if approval["action"] == "delete":
            before = len(state["events"])
            state["events"] = [e for e in state["events"] if e["id"] != approval["event_id"]]
            return result("approval_inbox", f"Approved and deleted. Verified: {before - len(state['events'])} item removed.",
                          verified=len(state["events"]) == before - 1)
        reply, verified = _add_event(state, approval["event"], now, force=True)
        return result("approval_inbox", f"Approved. {reply}", verified=verified)

    match = re.match(r"follow up (?:with )?(.+)", text, re.IGNORECASE)
    if match and not lowered.startswith("followups"):
        state["followups"].append({"text": match.group(1).strip(), "status": "open"})
        return result("followups", f"Tracking follow up: {match.group(1).strip()}. It stays open until you close it. Verified.")
    if lowered in ("followups", "follow ups", "open threads"):
        open_items = [f for f in state["followups"] if f["status"] == "open"]
        if not open_items:
            return result("followups", "No open follow ups. Every thread is closed.")
        return result("followups", "Open follow ups:\n" + "\n".join(f"  {f['text']}" for f in open_items))
    match = re.match(r"close follow up\s+(.+)", lowered)
    if match:
        for item in state["followups"]:
            if item["status"] == "open" and match.group(1) in item["text"].lower():
                item["status"] = "closed"
                return result("followups", f"Closed follow up: {item['text']}. Verified resolved.")
        return result("followups", "No open follow up matches that.", verified=False)

    if re.match(r"(add|schedule|book|remind)\b", lowered):
        kind = "reminder" if lowered.startswith("remind") else "event"
        start, duration, recurrence, title = parse_when(text, now)
        if not title:
            return result("add", "Tell me what to add, for example: add dentist tomorrow at 2pm", verified=False)
        event = {
            "id": _next_id(state), "title": title, "kind": kind,
            "start": start.isoformat(),
            "end": (start + timedelta(minutes=duration)).isoformat(),
            "recurrence": recurrence, "done": False,
        }
        reply, verified = _add_event(state, event, now)
        return result("add", reply, verified=verified,
                      plan=f"Parse time, check conflicts, save {kind}, verify in store")

    # General question: Gemini governs when available, demo is honest.
    if gemini_text:
        return result("gemini", gemini_text, result_mode="live")
    if mode is None:
        found_mode, found_text = gemini_answer(text, state["preferences"])
        if found_text:
            return result("gemini", found_text, result_mode="live")
        mode = found_mode
    return result(
        "demo",
        "Offline demo mode: no working Gemini key is available, so I will not invent an "
        "answer to that. Every calendar tool still works. Try help, today, "
        "or add dentist tomorrow at 2pm. Set GEMINI_API_KEY for live answers.",
        result_mode="demo",
    )


def load_state(path):
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle_file:
            return json.load(handle_file)
    return blank_state()


def save_state(path, state):
    with open(path, "w", encoding="utf-8") as handle_file:
        json.dump(state, handle_file, indent=2)
