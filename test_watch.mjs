import test from 'node:test';
import assert from 'node:assert/strict';
import { createWatch } from './watch.mjs';

const initial = { decision: 'CONTINUE', token: 'a'.repeat(64), task: 'task_1-A' };
const other = 'b'.repeat(64);

function setup(delay) {
  const jobs = [];
  const sent = [];
  const state = { value: { ...initial }, allowed: true };
  const timers = {
    setTimeout(run, ms) { return jobs.push({ run, ms, cleared: false }) - 1; },
    clearTimeout(id) { jobs[id].cleared = true; },
  };
  const watch = createWatch({
    timers, delay,
    allowed() {
      if (state.fail === 'allowed') throw Error();
      return state.allowed;
    },
    read() {
      if (state.fail === 'read') throw Error();
      return state.value;
    },
    send(value) {
      sent.push(value);
      if (state.fail === 'send') throw Error();
    },
  });
  const check = (enabled, scheduled) => assert.deepEqual(watch.status(), { enabled, scheduled });
  return { jobs, sent, state, watch, check };
}

test('explicit subscription, stable deadline, one shot per token across rearming', () => {
  const { watch, jobs, sent, state, check } = setup();
  watch.settled(true);
  check(false, false);
  watch.arm();
  watch.arm();
  watch.settled(true);
  check(true, true);
  assert.equal(jobs.length, 1);
  assert.equal(jobs[0].ms, 1800000);
  assert.deepEqual(sent, []);
  jobs[0].run();
  jobs[0].run();
  check(true, false);
  assert.deepEqual(sent, [initial]);
  watch.settled(true);
  assert.equal(jobs.length, 1);
  state.value.token = other;
  watch.settled(true);
  jobs[1].run();
  watch.stop();
  state.value = { ...initial };
  watch.arm();
  check(true, false);
  assert.deepEqual(sent, [initial, { ...initial, token: other }]);
});

for (const action of ['busy', 'suspend', 'stop', 'abort']) {
  test(`${action} invalidates queued callbacks and respects subscription`, () => {
    const { watch, jobs, sent, check } = setup(42);
    watch.arm();
    if (action === 'abort') watch.settled(false);
    else watch[action]();
    const enabled = action === 'busy' || action === 'suspend';
    check(enabled, false);
    assert.equal(jobs[0].cleared, true);
    watch.settled(true);
    check(enabled, enabled);
    if (!enabled) watch.arm();
    jobs[0].run();
    check(true, true);
    assert.deepEqual(sent, []);
    assert.equal(jobs[1].ms, 42);
    jobs[1].run();
    assert.deepEqual(sent, [initial]);
  });
}

test('settlement replaces changed snapshots and cancels ineligible ones', () => {
  const { watch, state, jobs, sent, check } = setup();
  watch.arm();
  state.value.token = other;
  watch.settled(true);
  assert.equal(jobs[0].cleared, true);
  jobs[0].run();
  check(true, true);
  state.value.decision = 'HOLD';
  watch.settled(true);
  check(true, false);
  state.value.decision = 'CONTINUE';
  jobs[1].run();
  assert.deepEqual(sent, []);
  watch.settled(true);
  jobs[2].run();
  assert.deepEqual(sent, [state.value]);
});

test('expiry compares both fields against a copy, without polling', () => {
  for (const change of [{ task: 'different' }, { token: other }]) {
    const { watch, state, jobs, sent, check } = setup();
    watch.arm();
    Object.assign(state.value, change);
    jobs[0].run();
    check(true, false);
    assert.deepEqual(sent, []);
    assert.equal(jobs.length, 1);
  }
});

test('authorization and valid CONTINUE required at scheduling and delivery', () => {
  const invalid = [
    { allowed: false }, { allowed: 1 }, { fail: 'allowed' }, { fail: 'read' }, { value: null },
    ...['COMPLETE', 'BLOCKED', 'PAUSED', 'HOLD', 'unknown'].map(decision => ({ value: { ...initial, decision } })),
    ...['A'.repeat(64), 'a'.repeat(63), 'a'.repeat(65), 'g'.repeat(64), [other]].map(token => ({ value: { ...initial, token } })),
    ...['', '../bad', 'a b', 'a\nb', 'a;cmd', 1].map(task => ({ value: { ...initial, task } })),
  ];
  for (const change of invalid) {
    const { watch, jobs, sent, state, check } = setup();
    watch.arm();
    Object.assign(state, change);
    jobs[0].run();
    watch.settled(true);
    check(true, false);
    assert.equal(jobs.length, 1);
    assert.deepEqual(sent, []);
  }
});

test('throwing notification cannot cause a second delivery attempt', () => {
  const { watch, jobs, state, sent, check } = setup();
  state.fail = 'send';
  watch.arm();
  jobs[0].run();
  watch.settled(true);
  check(true, false);
  assert.deepEqual(sent, [initial]);
});
