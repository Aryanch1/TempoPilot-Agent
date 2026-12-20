# TempoPilot Agent

A Jarvis like calendar and reminders assistant that understands plain
words, checks for conflicts before it books anything, and verifies every
change against your stored calendar before it calls anything done.

Built by Aryanmouli Cherupalli.

## What it does

- Add events and reminders in plain language: "add dentist tomorrow at
  2pm for 45 minutes", "schedule team call friday at 10:30am",
  "remind me every weekday at 9am to stand up and stretch",
  "remind me in 2 days at noon to call home".
- Recurring items: daily, every weekday, weekly, or every named weekday.
- Conflict detection across the next 14 days. A double booking never
  happens silently. It goes to an approval inbox with a risk label and a
  plain consequence line, and you approve, reject, or snooze it.
  Deletions need your yes too. Stale requests expire after 48 hours.
- Agenda views: today, tomorrow, this week.
- Free slot finding inside your work hours: "free time tomorrow",
  "find 90 minutes tomorrow".
- Preference memory that persists between sessions and can be viewed and
  cleared: "remember my workday starts at 8am", "preferences",
  "forget preferences".
- Daily briefing: today's agenda, first free block, open follow ups,
  approvals waiting.
- Follow up tracking: open threads stay open until you close them.
- Done and snooze: "done gym", "snooze dentist 30 minutes".
- Voice input and voice output where the platform allows, with a plain
  typed fallback message where it does not.
- Gemini governs general questions when a key is present. With no key
  the agent runs in clearly labelled offline demo mode, every calendar
  tool still works, and it refuses to invent answers.

## How it works

The agent loop is the same on desktop, mobile, and web: understand the
request, plan the steps, call the right tool on the local calendar
store, then verify the result against the stored state before reporting
back. Reality wins over the agent's own report. The Python engine
(`desktop/agent.py`, standard library only) and the JavaScript engine
(`lib/engine.js`) implement the same commands and are both covered by
tests.

## Run it on desktop (Windows exe)

Download `TempoPilot.exe` from the
[exe-v1.0.0 release](https://github.com/Aryanch1/TempoPilot-Agent/releases/tag/exe-v1.0.0)
and double click it. No install needed. The exe is unsigned, so Windows
SmartScreen may ask you to confirm the first time: choose More info,
then Run anyway.

For live Gemini answers, set your free Gemini key as an environment
variable before launching. In PowerShell:

```powershell
$env:GEMINI_API_KEY = "your-key-here"
.\TempoPilot.exe
```

Without a key the app opens in clearly labelled offline demo mode and
every calendar tool works.

## Run it on desktop (Python)

```bash
python desktop/cli.py "add dentist tomorrow at 2pm for 45 minutes"
python desktop/cli.py            # interactive, type help
python desktop/app.py            # desktop window
```

State lives in `tempopilot-state.json` beside where you run it, or set
`TEMPOPILOT_STATE` to a path. Set `GEMINI_API_KEY` in your environment
for live Gemini answers. The key is never stored in code or state.

## Run it on mobile (Android APK)

Download `TempoPilot.apk` from the
[apk-v1.0.0 release](https://github.com/Aryanch1/TempoPilot-Agent/releases/tag/apk-v1.0.0)
and install it. This build is signed with a debug key, so Android may
ask you to allow installing from your browser or files the first time.
Paste your free Gemini key in the app for live answers; it stays on
your device. Without it the app runs in clearly labelled offline demo
mode.

## Run it on mobile and web (Expo)

```bash
npm install
npm start          # scan the QR code with Expo Go
npm run web        # browser version
npm run export:web # static web build in dist/
```

On web, general questions go through the `/api/ask` endpoint, which
reads `GEMINI_API_KEY` from the server environment only.

## Example session (real local run)

```text
$ python desktop/cli.py "remember my workday starts at 8am"
[offline demo mode] plan: Use memory
Saved: workday starts at 8:00. Verified in memory.

$ python desktop/cli.py "add dentist tomorrow at 2pm for 45 minutes"
[offline demo mode] plan: Parse time, check conflicts, save event, verify in store
Added event 'dentist' on Mon Dec 21, 2:00 PM. Verified in your calendar.

$ python desktop/cli.py "remind me every weekday at 9am to stand up and stretch"
[offline demo mode] plan: Parse time, check conflicts, save reminder, verify in store
Added reminder 'stand up and stretch' on Mon Dec 21, 9:00 AM, repeating weekdays. Verified in your calendar.

$ python desktop/cli.py "add haircut tomorrow at 2:30pm"
[offline demo mode] plan: Parse time, check conflicts, save event, verify in store
Conflict found. Adding 'haircut' overlaps 'dentist' at Mon Dec 21, 2:00 PM. Approving books both. I put it in the approval inbox as request 5. Say approve 5 to book both, or reject 5.

$ python desktop/cli.py "free time tomorrow"
[offline demo mode] plan: Use free_slots
Free blocks of 30+ minutes on Monday Dec 21:
  08:00 AM to 09:00 AM (60 minutes)
  10:00 AM to 02:00 PM (240 minutes)
  02:45 PM to 05:00 PM (135 minutes)
```

The full 16 command trial session is in `examples/trial-session.txt`.

## Tests

```bash
python -m pytest tests/test_agent.py -q   # 18 passed
npm test                                  # 9 JavaScript engine tests passed
npm run typecheck
npm run lint
```

## Tech used

Python 3 standard library for the desktop agent and CLI, Tkinter for the
desktop window, PyInstaller on GitHub Actions for the Windows exe,
Expo and React Native for mobile and web, Gemini for general questions
with an offline demo fallback.

## License

MIT License

Copyright (c) 2026 Aryanmouli Cherupalli
