// TempoPilot engine tests (mobile and web). Author: Aryanmouli Cherupalli.
const test = require('node:test');
const assert = require('node:assert');
const { blankState, handle, parseWhen, freeSlots } = require('../lib/engine');

const NOW = new Date(2026, 11, 20, 8, 0, 0); // Sunday Dec 20 2026
const run = (state, command, options) => handle(state, command, { now: NOW, ...(options || {}) });

test('add tomorrow with duration', () => {
  const state = blankState();
  const result = run(state, 'add dentist tomorrow at 2pm for 45 minutes');
  assert.strictEqual(result.verified, true);
  assert.strictEqual(state.events[0].title, 'dentist');
  assert.strictEqual(new Date(state.events[0].start).getHours(), 14);
  assert.strictEqual(new Date(state.events[0].end).getMinutes(), 45);
});

test('weekday name parsing', () => {
  const parsed = parseWhen('schedule team call friday at 10:30am', NOW);
  assert.strictEqual(parsed.start.getDay(), 5);
  assert.strictEqual(parsed.title, 'team call');
});

test('every weekday reminder skips weekend', () => {
  const state = blankState();
  run(state, 'remind me every weekday at 9am to stand up and stretch');
  assert.strictEqual(state.events[0].recurrence, 'weekdays');
  assert.strictEqual(new Date(state.events[0].start).getDay(), 1);
  assert.strictEqual(state.events[0].title, 'stand up and stretch');
});

test('conflict goes to approval inbox and approve books both', () => {
  const state = blankState();
  run(state, 'add dentist tomorrow at 2pm');
  const result = run(state, 'add haircut tomorrow at 2:30pm');
  assert.match(result.reply, /Conflict/);
  assert.strictEqual(state.events.length, 1);
  run(state, `approve ${state.approvals[0].id}`);
  assert.strictEqual(state.events.length, 2);
});

test('delete needs approval', () => {
  const state = blankState();
  run(state, 'add dentist tomorrow at 2pm');
  run(state, 'delete dentist');
  assert.strictEqual(state.events.length, 1);
  run(state, `approve ${state.approvals[0].id}`);
  assert.strictEqual(state.events.length, 0);
});

test('free slots and remembered workday', () => {
  const state = blankState();
  run(state, 'remember my workday starts at 8am');
  const slots = freeSlots(state, NOW, 30);
  assert.strictEqual(slots[0][0].getHours(), 8);
});

test('briefing and follow ups', () => {
  const state = blankState();
  run(state, 'follow up with Sam about the invoice');
  assert.match(run(state, 'briefing').reply, /Open follow ups: 1/);
  run(state, 'close follow up Sam');
  assert.match(run(state, 'followups').reply, /No open follow ups/);
});

test('demo mode never invents', () => {
  const state = blankState();
  const result = run(state, 'what is the capital of France');
  assert.strictEqual(result.mode, 'demo');
  assert.match(result.reply, /will not invent/);
});

test('snooze and done', () => {
  const state = blankState();
  run(state, 'add gym today at 6pm');
  run(state, 'snooze gym 30 minutes');
  assert.strictEqual(new Date(state.events[0].start).getMinutes(), 30);
  run(state, 'done gym');
  assert.strictEqual(state.events[0].done, true);
});
