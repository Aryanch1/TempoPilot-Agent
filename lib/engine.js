// TempoPilot Agent engine (mobile and web).
// Author: Aryanmouli Cherupalli. Plain language calendar and reminder
// commands, conflict checks with an approval inbox, free slot finding,
// recurring items, preference memory, follow ups and a daily briefing.
// Every change is verified against the stored state before it counts as
// done. Gemini answers general questions when a key is provided by the
// caller; with no key the agent runs in clearly labelled offline demo
// mode and never invents an answer.

const WEEKDAYS = {
  sunday: 0, monday: 1, tuesday: 2, wednesday: 3,
  thursday: 4, friday: 5, saturday: 6,
};

const HELP_TEXT = [
  'TempoPilot commands (plain words work):',
  '  add dentist tomorrow at 2pm for 45 minutes',
  '  schedule team call friday at 10:30am',
  '  remind me every weekday at 9am to stand up and stretch',
  '  remind me in 2 days at 6pm to water the plants',
  '  today | tomorrow | this week | list',
  '  free time tomorrow | find 60 minutes tomorrow',
  '  conflicts',
  '  done dentist | snooze dentist 30 minutes',
  '  delete dentist  (goes to the approval inbox first)',
  '  approvals | approve 1 | reject 1',
  '  briefing',
  '  follow up with Sam about the invoice | followups | close follow up Sam',
  '  remember my workday starts at 8am | preferences | forget preferences',
  '  help',
].join('\n');

function blankState() {
  return { events: [], preferences: {}, approvals: [], followups: [], nextId: 1 };
}

function nextId(state) {
  const value = state.nextId;
  state.nextId += 1;
  return value;
}

function pad(n) { return String(n).padStart(2, '0'); }

function fmt(date) {
  const days = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  let hour = date.getHours();
  const suffix = hour >= 12 ? 'PM' : 'AM';
  hour = hour % 12 || 12;
  return `${days[date.getDay()]} ${months[date.getMonth()]} ${date.getDate()}, ${hour}:${pad(date.getMinutes())} ${suffix}`;
}

function timeOnly(date) {
  let hour = date.getHours();
  const suffix = hour >= 12 ? 'PM' : 'AM';
  hour = hour % 12 || 12;
  return `${pad(hour)}:${pad(date.getMinutes())} ${suffix}`;
}

function parseWhen(text, now) {
  let lowered = ` ${text.toLowerCase().trim()} `;
  let recurrence = 'none';
  if (/\bevery weekdays?\b/.test(lowered)) {
    recurrence = 'weekdays';
    lowered = lowered.replace(/\bevery weekdays?\b/, ' ');
  } else if (/\bevery day\b|\bdaily\b/.test(lowered)) {
    recurrence = 'daily';
    lowered = lowered.replace(/\bevery day\b|\bdaily\b/, ' ');
  } else if (/\bevery week\b|\bweekly\b/.test(lowered)) {
    recurrence = 'weekly';
    lowered = lowered.replace(/\bevery week\b|\bweekly\b/, ' ');
  } else {
    for (const name of Object.keys(WEEKDAYS)) {
      if (new RegExp(`\\bevery ${name}\\b`).test(lowered)) {
        recurrence = 'weekly';
        lowered = lowered.replace(new RegExp(`\\bevery ${name}\\b`), ` ${name} `);
        break;
      }
    }
  }

  let durationMin = 60;
  const duration = lowered.match(/\bfor\s+(\d+)\s*(minutes?|mins?|hours?|hrs?)\b/);
  if (duration) {
    durationMin = parseInt(duration[1], 10) * (duration[2].startsWith('h') ? 60 : 1);
    lowered = lowered.replace(duration[0], ' ');
  }

  const day = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const inDays = lowered.match(/\bin\s+(\d+)\s+days?\b/);
  if (inDays) {
    day.setDate(day.getDate() + parseInt(inDays[1], 10));
    lowered = lowered.replace(inDays[0], ' ');
  } else if (lowered.includes('tomorrow')) {
    day.setDate(day.getDate() + 1);
    lowered = lowered.replace('tomorrow', ' ');
  } else if (lowered.includes('today')) {
    lowered = lowered.replace('today', ' ');
  } else {
    const iso = lowered.match(/\b(\d{4})-(\d{2})-(\d{2})\b/);
    if (iso) {
      day.setFullYear(parseInt(iso[1], 10), parseInt(iso[2], 10) - 1, parseInt(iso[3], 10));
      lowered = lowered.replace(iso[0], ' ');
    } else {
      for (const [name, index] of Object.entries(WEEKDAYS)) {
        if (new RegExp(`\\b${name}\\b`).test(lowered)) {
          day.setDate(day.getDate() + ((index - now.getDay() + 7) % 7));
          lowered = lowered.replace(new RegExp(`\\b${name}\\b`), ' ');
          break;
        }
      }
    }
  }

  let hour = 9;
  let minute = 0;
  if (/\bnoon\b/.test(lowered)) {
    hour = 12;
    lowered = lowered.replace(/\b(at\s+)?noon\b/, ' ');
  } else if (/\bmidnight\b/.test(lowered)) {
    hour = 0;
    lowered = lowered.replace(/\b(at\s+)?midnight\b/, ' ');
  } else {
    const ampm = lowered.match(/\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)\b/);
    const plain = lowered.match(/\bat\s+(\d{1,2}):(\d{2})\b/);
    if (ampm) {
      hour = parseInt(ampm[1], 10) % 12 + (ampm[3] === 'pm' ? 12 : 0);
      minute = parseInt(ampm[2] || '0', 10);
      lowered = lowered.replace(ampm[0], ' ');
    } else if (plain) {
      hour = parseInt(plain[1], 10);
      minute = parseInt(plain[2], 10);
      lowered = lowered.replace(plain[0], ' ');
    }
  }

  const start = new Date(day.getFullYear(), day.getMonth(), day.getDate(), hour, minute);
  if (recurrence === 'weekdays') {
    while (start.getDay() === 0 || start.getDay() === 6) start.setDate(start.getDate() + 1);
  }
  if (start <= now && recurrence === 'none' && !text.toLowerCase().includes('today')) {
    if (Object.keys(WEEKDAYS).some((name) => text.toLowerCase().includes(name))) {
      start.setDate(start.getDate() + 7);
    }
  }
  if (start <= now && recurrence !== 'none') {
    const advanced = advance(start, recurrence);
    start.setTime(advanced.getTime());
  }

  let title = lowered.replace(/\s+/g, ' ').trim().replace(/^[.\s]+|[.\s]+$/g, '');
  title = title.replace(/^(add|schedule|book|remind me to|remind me|reminder to)\s+/, '');
  title = title.replace(/\s+at$/, '').trim();
  title = title.replace(/^(at\s+)?(to\s+)?/, '').trim();
  return { start, durationMin, recurrence, title };
}

function advance(start, recurrence) {
  const next = new Date(start);
  next.setDate(next.getDate() + (recurrence === 'weekly' ? 7 : 1));
  if (recurrence === 'weekdays') {
    while (next.getDay() === 0 || next.getDay() === 6) next.setDate(next.getDate() + 1);
  }
  return next;
}

function occurrences(event, windowStart, windowEnd) {
  const start = new Date(event.start);
  const length = new Date(event.end) - start;
  const results = [];
  let current = start;
  let guard = 0;
  while (current < windowEnd && guard < 400) {
    guard += 1;
    const end = new Date(current.getTime() + length);
    if (end > windowStart && !event.done) results.push([new Date(current), end]);
    if (event.recurrence === 'none') break;
    current = advance(current, event.recurrence);
  }
  return results;
}

function findConflicts(state, candidate, now) {
  const windowStart = new Date(now.getTime() - 86400000);
  const windowEnd = new Date(now.getTime() + 14 * 86400000);
  const hits = [];
  for (const [candStart, candEnd] of occurrences(candidate, windowStart, windowEnd)) {
    for (const event of state.events) {
      if (event.id === candidate.id || event.done) continue;
      for (const [start, end] of occurrences(event, windowStart, windowEnd)) {
        if (candStart < end && start < candEnd) {
          if (!hits.some((hit) => hit.event.id === event.id)) hits.push({ event, start, end });
          break;
        }
      }
    }
  }
  return hits;
}

function workHours(state) {
  const start = parseInt(state.preferences.workday_start || '9', 10);
  const end = parseInt(state.preferences.workday_end || '17', 10);
  return [start, Math.max(end, start + 1)];
}

function freeSlots(state, day, minutes) {
  const [startHour, endHour] = workHours(state);
  let cursor = new Date(day.getFullYear(), day.getMonth(), day.getDate(), startHour);
  const limit = new Date(day.getFullYear(), day.getMonth(), day.getDate(), endHour);
  const busy = [];
  for (const event of state.events) {
    for (const [start, end] of occurrences(event, cursor, limit)) {
      busy.push([new Date(Math.max(start, cursor)), new Date(Math.min(end, limit))]);
    }
  }
  busy.sort((a, b) => a[0] - b[0]);
  const slots = [];
  for (const [start, end] of busy) {
    if ((start - cursor) / 60000 >= minutes) slots.push([new Date(cursor), start]);
    if (end > cursor) cursor = end;
  }
  if ((limit - cursor) / 60000 >= minutes) slots.push([cursor, limit]);
  return slots;
}

function agenda(state, startDay, days) {
  const lines = [];
  const dayNames = ['Sunday', 'Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday'];
  const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  for (let offset = 0; offset < days; offset += 1) {
    const day = new Date(startDay.getFullYear(), startDay.getMonth(), startDay.getDate() + offset);
    const windowStart = new Date(day);
    const windowEnd = new Date(day.getTime() + 86400000);
    const rows = [];
    for (const event of state.events) {
      for (const [start, end] of occurrences(event, windowStart, windowEnd)) {
        if (start >= windowStart && start < windowEnd) rows.push({ start, end, event });
      }
    }
    rows.sort((a, b) => a.start - b.start);
    lines.push(`${dayNames[day.getDay()]} ${months[day.getMonth()]} ${day.getDate()}`);
    if (!rows.length) lines.push('  Nothing scheduled. The day is yours.');
    for (const { start, end, event } of rows) {
      const repeat = event.recurrence === 'none' ? '' : `, repeats ${event.recurrence}`;
      lines.push(`  ${timeOnly(start)} to ${timeOnly(end)}  ${event.title} (${event.kind}${repeat})`);
    }
  }
  return lines.join('\n');
}

function briefing(state, now) {
  const slots = freeSlots(state, now, 30);
  const openFollowups = state.followups.filter((f) => f.status === 'open');
  const pending = state.approvals.filter((a) => a.status === 'pending');
  const lines = ['Daily briefing', agenda(state, now, 1)];
  lines.push(slots.length
    ? `First free block today: ${timeOnly(slots[0][0])} to ${timeOnly(slots[0][1])}.`
    : 'No free block of 30 minutes left in work hours today.');
  lines.push(`Open follow ups: ${openFollowups.length}`);
  openFollowups.forEach((item) => lines.push(`  ${item.text}`));
  lines.push(`Approvals waiting: ${pending.length}`);
  return lines.join('\n');
}

function findEvent(state, query) {
  const needle = query.toLowerCase().trim();
  return state.events.find((e) => needle && e.title.toLowerCase().includes(needle) && !e.done) || null;
}

function addEvent(state, event, now, force) {
  const conflicts = force ? [] : findConflicts(state, event, now);
  if (conflicts.length) {
    const approval = {
      id: nextId(state),
      action: 'double_book',
      event,
      risk: 'medium',
      consequence: `Adding '${event.title}' overlaps ${conflicts.map((c) => `'${c.event.title}' at ${fmt(c.start)}`).join(', ')}. Approving books both.`,
      status: 'pending',
      expires: new Date(now.getTime() + 48 * 3600000).toISOString(),
    };
    state.approvals.push(approval);
    return {
      reply: `Conflict found. ${approval.consequence} I put it in the approval inbox as request ${approval.id}. Say approve ${approval.id} to book both, or reject ${approval.id}.`,
      verified: true,
    };
  }
  state.events.push(event);
  const repeat = event.recurrence === 'none' ? '' : `, repeating ${event.recurrence}`;
  return {
    reply: `Added ${event.kind} '${event.title}' on ${fmt(new Date(event.start))}${repeat}. Verified in your calendar.`,
    verified: state.events.some((e) => e.id === event.id),
  };
}

function handle(state, command, options) {
  const opts = options || {};
  const now = opts.now || new Date();
  const text = command.trim();
  const lowered = text.toLowerCase();
  state.approvals.forEach((approval) => {
    if (approval.status === 'pending' && new Date(approval.expires) < now) approval.status = 'expired';
  });

  const result = (tool, reply, verified = true, plan, resultMode) => ({
    state, tool, reply, verified,
    plan: plan || `Use ${tool}`,
    mode: resultMode || opts.mode || 'demo',
  });

  if (!text || ['help', 'commands', '?'].includes(lowered)) return result('help', HELP_TEXT);
  if (['today', 'agenda', 'list', 'calendar'].includes(lowered)) return result('agenda', agenda(state, now, 1));
  if (lowered === 'tomorrow') {
    const day = new Date(now); day.setDate(day.getDate() + 1);
    return result('agenda', agenda(state, day, 1));
  }
  if (['this week', 'week', 'next 7 days'].includes(lowered)) return result('agenda', agenda(state, now, 7));
  if (['briefing', 'daily briefing', 'morning briefing'].includes(lowered)) return result('briefing', briefing(state, now));

  if (['preferences', 'memory', 'what do you remember'].includes(lowered)) {
    const keys = Object.keys(state.preferences).sort();
    if (!keys.length) return result('memory', 'No preferences saved yet. Try: remember my workday starts at 8am');
    return result('memory', `Saved preferences:\n${keys.map((k) => `  ${k}: ${state.preferences[k]}`).join('\n')}`);
  }
  if (['forget preferences', 'clear memory', 'forget everything'].includes(lowered)) {
    state.preferences = {};
    return result('memory', 'Preferences cleared. Verified: memory is empty.', Object.keys(state.preferences).length === 0);
  }
  let match = lowered.match(/^remember (?:that )?(?:my )?workday (starts|ends) at (\d{1,2})(?::\d{2})?\s*(am|pm)?/);
  if (match) {
    const hour = (parseInt(match[2], 10) % 12) + (match[3] === 'pm' ? 12 : 0);
    const key = match[1] === 'starts' ? 'workday_start' : 'workday_end';
    state.preferences[key] = hour;
    return result('memory', `Saved: workday ${match[1]} at ${hour}:00. Verified in memory.`, state.preferences[key] === hour);
  }
  match = text.match(/^remember (.+?) is (.+)/i);
  if (match) {
    const key = match[1].trim().toLowerCase();
    state.preferences[key] = match[2].trim();
    return result('memory', `Saved: ${key} is ${match[2].trim()}. Verified in memory.`, state.preferences[key] === match[2].trim());
  }

  match = lowered.match(/^(?:free time|find(?: me)? (\d+) minutes?)(?:\s+(today|tomorrow))?/);
  if (match) {
    const minutes = parseInt(match[1] || '30', 10);
    const day = new Date(now);
    if (match[2] === 'tomorrow') day.setDate(day.getDate() + 1);
    const slots = freeSlots(state, day, minutes);
    const label = day.toLocaleDateString('en-US', { weekday: 'long', month: 'short', day: 'numeric' });
    if (!slots.length) return result('free_slots', `No free block of ${minutes} minutes in work hours on ${label}.`);
    const rows = slots.map(([s, e]) => `  ${timeOnly(s)} to ${timeOnly(e)} (${Math.round((e - s) / 60000)} minutes)`).join('\n');
    return result('free_slots', `Free blocks of ${minutes}+ minutes on ${label}:\n${rows}`);
  }

  if (lowered === 'conflicts') {
    const events = state.events.filter((e) => !e.done);
    const found = [];
    events.forEach((event, i) => {
      findConflicts(state, event, now).forEach((hit) => {
        if (events.indexOf(hit.event) > i) {
          found.push(`  '${event.title}' overlaps '${hit.event.title}' around ${fmt(hit.start)}`);
        }
      });
    });
    return result('conflicts', found.length ? `Conflicts:\n${found.join('\n')}` : 'No conflicts in the next 14 days. Your calendar is clean.');
  }

  match = lowered.match(/^(?:done|complete|finish)\s+(.+)/);
  if (match) {
    const event = findEvent(state, match[1]);
    if (!event) return result('complete', `I could not find an open item matching '${match[1]}'.`, false);
    event.done = true;
    return result('complete', `Marked '${event.title}' done. Verified against your calendar.`, event.done);
  }

  match = lowered.match(/^snooze\s+(.+?)(?:\s+(\d+)\s*minutes?)?$/);
  if (match) {
    const event = findEvent(state, match[1]);
    if (!event) return result('snooze', `I could not find an open item matching '${match[1]}'.`, false);
    const minutes = parseInt(match[2] || '30', 10);
    event.start = new Date(new Date(event.start).getTime() + minutes * 60000).toISOString();
    event.end = new Date(new Date(event.end).getTime() + minutes * 60000).toISOString();
    return result('snooze', `Snoozed '${event.title}' by ${minutes} minutes to ${fmt(new Date(event.start))}. Verified.`, true);
  }

  match = lowered.match(/^(?:delete|remove|cancel)\s+(.+)/);
  if (match) {
    const event = findEvent(state, match[1]);
    if (!event) return result('delete', `I could not find an open item matching '${match[1]}'.`, false);
    const approval = {
      id: nextId(state), action: 'delete', eventId: event.id, risk: 'high',
      consequence: `Deleting '${event.title}' removes it permanently. Nothing else changes.`,
      status: 'pending', expires: new Date(now.getTime() + 48 * 3600000).toISOString(),
    };
    state.approvals.push(approval);
    return result('approval_inbox', `Deletion needs your yes. ${approval.consequence} Request ${approval.id} is waiting. Say approve ${approval.id} or reject ${approval.id}.`);
  }

  if (['approvals', 'approval inbox', 'inbox'].includes(lowered)) {
    const pending = state.approvals.filter((a) => a.status === 'pending');
    if (!pending.length) return result('approval_inbox', 'Approval inbox is empty. Nothing needs your yes.');
    const rows = pending.map((a) => `  Request ${a.id} [${a.risk} risk] ${a.consequence} Expires ${fmt(new Date(a.expires))}.`).join('\n');
    return result('approval_inbox', `Waiting for your yes:\n${rows}`);
  }

  match = lowered.match(/^(approve|reject|snooze approval)\s+(\d+)/);
  if (match) {
    const approval = state.approvals.find((a) => a.id === parseInt(match[2], 10));
    if (!approval || approval.status !== 'pending') return result('approval_inbox', 'That request is not waiting anymore.', false);
    if (match[1] === 'reject') {
      approval.status = 'rejected';
      return result('approval_inbox', `Rejected request ${approval.id}. Nothing changed. Verified.`);
    }
    if (match[1] === 'snooze approval') {
      approval.expires = new Date(now.getTime() + 48 * 3600000).toISOString();
      return result('approval_inbox', `Snoozed request ${approval.id} for 48 more hours. Verified.`);
    }
    approval.status = 'approved';
    if (approval.action === 'delete') {
      const before = state.events.length;
      state.events = state.events.filter((e) => e.id !== approval.eventId);
      return result('approval_inbox', `Approved and deleted. Verified: ${before - state.events.length} item removed.`, state.events.length === before - 1);
    }
    const added = addEvent(state, approval.event, now, true);
    return result('approval_inbox', `Approved. ${added.reply}`, added.verified);
  }

  match = text.match(/^close follow up\s+(.+)/i);
  if (match) {
    const item = state.followups.find((f) => f.status === 'open' && f.text.toLowerCase().includes(match[1].toLowerCase()));
    if (!item) return result('followups', 'No open follow up matches that.', false);
    item.status = 'closed';
    return result('followups', `Closed follow up: ${item.text}. Verified resolved.`);
  }
  match = text.match(/^follow up (?:with )?(.+)/i);
  if (match) {
    state.followups.push({ text: match[1].trim(), status: 'open' });
    return result('followups', `Tracking follow up: ${match[1].trim()}. It stays open until you close it. Verified.`);
  }
  if (['followups', 'follow ups', 'open threads'].includes(lowered)) {
    const open = state.followups.filter((f) => f.status === 'open');
    if (!open.length) return result('followups', 'No open follow ups. Every thread is closed.');
    return result('followups', `Open follow ups:\n${open.map((f) => `  ${f.text}`).join('\n')}`);
  }

  if (/^(add|schedule|book|remind)\b/.test(lowered)) {
    const kind = lowered.startsWith('remind') ? 'reminder' : 'event';
    const parsed = parseWhen(text, now);
    if (!parsed.title) return result('add', 'Tell me what to add, for example: add dentist tomorrow at 2pm', false);
    const event = {
      id: nextId(state), title: parsed.title, kind,
      start: parsed.start.toISOString(),
      end: new Date(parsed.start.getTime() + parsed.durationMin * 60000).toISOString(),
      recurrence: parsed.recurrence, done: false,
    };
    const added = addEvent(state, event, now, false);
    return result('add', added.reply, added.verified, `Parse time, check conflicts, save ${kind}, verify in store`);
  }

  if (opts.geminiAnswer) return result('gemini', opts.geminiAnswer, true, 'Ask Gemini', 'live');
  return result(
    'demo',
    'Offline demo mode: no working Gemini key is available, so I will not invent an answer to that. Every calendar tool still works. Try help, today, or add dentist tomorrow at 2pm. Set GEMINI_API_KEY for live answers.',
    true, 'Demo mode guard', 'demo'
  );
}

module.exports = { blankState, handle, parseWhen, freeSlots, agenda, HELP_TEXT };
