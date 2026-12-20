"""TempoPilot engine tests. Author: Aryanmouli Cherupalli."""

import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "desktop"))
from agent import agenda, blank_state, free_slots, handle, parse_when  # noqa: E402

NOW = datetime(2026, 12, 20, 8, 0)  # a Sunday


def run(state, command):
    return handle(state, command, now=NOW)


def test_add_tomorrow_with_duration():
    state = blank_state()
    result = run(state, "add dentist tomorrow at 2pm for 45 minutes")
    assert result["verified"]
    event = state["events"][0]
    assert event["title"] == "dentist"
    assert event["start"].startswith("2026-12-21T14:00")
    assert event["end"].startswith("2026-12-21T14:45")


def test_weekday_name_and_time():
    start, duration, recurrence, title = parse_when(
        "schedule team call friday at 10:30am", NOW)
    assert start.weekday() == 4 and start.hour == 10 and start.minute == 30
    assert title == "team call" and duration == 60 and recurrence == "none"


def test_every_weekday_reminder_skips_weekend():
    state = blank_state()
    result = run(state, "remind me every weekday at 9am to stand up and stretch")
    assert result["verified"]
    event = state["events"][0]
    assert event["kind"] == "reminder" and event["recurrence"] == "weekdays"
    assert event["title"] == "stand up and stretch"
    assert datetime.fromisoformat(event["start"]).weekday() == 0  # Monday


def test_in_days_and_noon():
    start, _, _, title = parse_when("remind me in 2 days at noon to call home", NOW)
    assert start.day == 22 and start.hour == 12 and title == "call home"


def test_conflict_goes_to_approval_inbox():
    state = blank_state()
    run(state, "add dentist tomorrow at 2pm")
    result = run(state, "add haircut tomorrow at 2:30pm")
    assert "Conflict" in result["reply"]
    assert len(state["events"]) == 1
    assert state["approvals"][0]["risk"] == "medium"
    approved = run(state, f"approve {state['approvals'][0]['id']}")
    assert approved["verified"] and len(state["events"]) == 2


def test_reject_conflict_changes_nothing():
    state = blank_state()
    run(state, "add dentist tomorrow at 2pm")
    run(state, "add haircut tomorrow at 2:30pm")
    run(state, f"reject {state['approvals'][0]['id']}")
    assert len(state["events"]) == 1


def test_delete_needs_approval():
    state = blank_state()
    run(state, "add dentist tomorrow at 2pm")
    result = run(state, "delete dentist")
    assert "needs your yes" in result["reply"]
    assert len(state["events"]) == 1
    run(state, f"approve {state['approvals'][0]['id']}")
    assert len(state["events"]) == 0


def test_free_slots_respect_work_hours():
    state = blank_state()
    run(state, "add focus block today at 9am for 2 hours")
    slots = free_slots(state, NOW.date(), 60)
    assert slots and slots[0][0].hour == 11


def test_remember_workday_changes_free_slots():
    state = blank_state()
    run(state, "remember my workday starts at 8am")
    assert state["preferences"]["workday_start"] == 8
    slots = free_slots(state, NOW.date(), 30)
    assert slots[0][0].hour == 8


def test_preferences_view_and_clear():
    state = blank_state()
    run(state, "remember dentist is Dr Rao")
    assert "Dr Rao" in run(state, "preferences")["reply"]
    run(state, "forget preferences")
    assert state["preferences"] == {}


def test_done_and_snooze():
    state = blank_state()
    run(state, "add gym today at 6pm")
    run(state, "snooze gym 30 minutes")
    assert state["events"][0]["start"].endswith("18:30:00")
    run(state, "done gym")
    assert state["events"][0]["done"] is True
    assert "gym" not in agenda(state, NOW.date(), 1)


def test_agenda_and_week():
    state = blank_state()
    run(state, "add dentist tomorrow at 2pm")
    assert "dentist" in run(state, "tomorrow")["reply"]
    assert "dentist" in run(state, "this week")["reply"]


def test_briefing_counts():
    state = blank_state()
    run(state, "follow up with Sam about the invoice")
    reply = run(state, "briefing")["reply"]
    assert "Open follow ups: 1" in reply and "Sam" in reply


def test_followup_close_only_when_resolved():
    state = blank_state()
    run(state, "follow up with Sam about the invoice")
    run(state, "close follow up Sam")
    assert "No open follow ups" in run(state, "followups")["reply"]


def test_approval_expiry():
    state = blank_state()
    run(state, "add dentist tomorrow at 2pm")
    run(state, "delete dentist")
    later = NOW + timedelta(hours=49)
    result = handle(state, "approvals", now=later)
    assert "empty" in result["reply"]
    assert len(state["events"]) == 1


def test_demo_mode_never_invents(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    state = blank_state()
    result = run(state, "what is the capital of France")
    assert result["mode"] == "demo"
    assert "will not invent" in result["reply"]


def test_gemini_text_passes_through():
    state = blank_state()
    result = handle(state, "plan my focus", now=NOW,
                    gemini_text="Start with the hardest task.", mode="live")
    assert result["mode"] == "live" and "hardest" in result["reply"]


def test_unknown_item_is_not_verified():
    state = blank_state()
    result = run(state, "done nothinghere")
    assert result["verified"] is False
