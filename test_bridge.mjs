import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdirSync, mkdtempSync, readdirSync, rmSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';
import { install } from './bridge.mjs';

const delay = 30 * 60 * 1000;
const nextToken = 'b'.repeat(64);

function setup(t) {
  const cwd = mkdtempSync(join(process.cwd(), '.bridge-test-'));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const root = join(cwd, 'artifacts', 'Swarm2', 'demo', 'outer');
  mkdirSync(root, { recursive: true });
  const state = { generation: '1'.repeat(64), token: 'a'.repeat(64), task: 'check', decision: 'CONTINUE' };
  const ctx = {
    cwd, mode: 'tui', model: { provider: 'openai', id: 'gpt-6.3-astra' },
    sessionManager: { getSessionId: () => 'test-session' },
    isIdle: () => true, hasPendingMessages: () => false,
    ui: { getEditorText: () => '', notify() {} },
  };
  const handlers = new Map();
  const sent = [];
  t.mock.timers.enable({ apis: ['setTimeout'] });
  install({
    on: (name, fn) => handlers.set(name, fn),
    registerCommand: (name, command) => handlers.set(name, command.handler),
    sendUserMessage: text => sent.push(text),
  }, {
    timers: globalThis,
    readState(path) {
      assert.equal(path, root);
      return { ...state };
    },
  });
  const emit = (name, event = {}) => handlers.get(name)(event, ctx);
  const tick = (ms = delay) => t.mock.timers.tick(ms);
  const notices = () => readdirSync(root).filter(name => name.startsWith('notice-')).sort();
  function settle(entries = []) {
    emit('agent_start');
    emit('message_end', { message: { role: 'assistant', stopReason: 'stop' } });
    return emit('agent_before_settle', { entries });
  }
  function scheduleFallback() {
    emit('agent_start');
    emit('message_end', { message: { role: 'assistant', stopReason: 'length' } });
    assert.equal(emit('agent_before_settle', { entries: [] }), undefined);
    emit('agent_settled');
  }
  function expectQuiet() {
    assert.equal(settle(), undefined);
    emit('agent_settled');
    tick();
    assert.deepEqual(sent, []);
    assert.deepEqual(notices(), []);
  }
  emit('swarm-loop', 'on demo');
  emit('input', { text: '继续' });
  const scope = emit('before_agent_start', { messageType: 'user', prompt: '继续' }).message;
  assert.equal(scope.customType, 'swarm-scope');
  assert.match(scope.content, /artifacts\/Swarm2\/demo\/outer，任务 check/);
  return { emit, settle, scheduleFallback, expectQuiet, state, root, sent, tick, notices, scope };
}

test('agent_before_settle returns continue:true with preserved entries and one hidden instruction per token', t => {
  const { settle, state, notices, scope, sent } = setup(t);
  const original = { type: 'message', message: { role: 'assistant', stopReason: 'stop' } };
  const entries = Object.freeze([original]);
  const result = settle(entries);
  assert.equal(result.continue, true);
  assert.deepEqual(result.entries, [original, {
    type: 'custom_message', customType: 'swarm-continue', display: false, content: scope.content,
  }]);
  const first = `notice-${state.token}`;
  assert.deepEqual(notices(), [first]);
  assert.equal(settle(), undefined);
  state.token = nextToken;
  state.task = 'review';
  const next = settle();
  assert.equal(next.continue, true);
  assert.match(next.entries[0].content, /任务 review/);
  assert.deepEqual(notices(), [first, `notice-${nextToken}`]);
  assert.deepEqual(sent, []);
});

test('immediate and timer share one notice claim', t => {
  const { settle, emit, tick, sent, notices, state } = setup(t);
  assert.equal(settle().continue, true);
  assert.equal(settle(), undefined);
  tick();
  assert.deepEqual(sent, []);
  emit('agent_settled');
  tick(delay - 1);
  assert.deepEqual(sent, []);
  tick(1);
  assert.deepEqual(sent, []);
  assert.deepEqual(notices(), [`notice-${state.token}`]);
  assert.equal(settle(), undefined);
  emit('agent_settled');
  tick();
  assert.deepEqual(sent, []);
});

test('length settlement schedules a fallback without an immediate notice', t => {
  const f = setup(t);
  f.scheduleFallback();
  f.tick();
  assert.deepEqual(f.sent, ['继续']);
  assert.deepEqual(f.notices(), [`notice-${f.state.token}`]);
});

for (const [reason, change] of Object.entries({
  'changed input': f => f.emit('input', { text: '改为只汇报风险' }),
  complete: f => { f.state.decision = 'COMPLETE'; },
  'authorization generation replaced': f => { f.state.generation = '2'.repeat(64); },
  'explicit off': f => f.emit('swarm-loop', 'off'),
  'pause marker': f => writeFileSync(join(f.root, '..', '..', 'MAX.PAUSE'), ''),
  'outer STOP': f => writeFileSync(join(f.root, 'STOP'), ''),
})) {
  test(`${reason} blocks immediate continuation and fallback`, t => {
    const f = setup(t);
    change(f);
    f.expectQuiet();
  });
  test(`${reason} prevents delivery of an already scheduled fallback`, t => {
    const f = setup(t);
    f.scheduleFallback();
    f.tick(delay - 1);
    change(f);
    f.tick(1);
    assert.deepEqual(f.sent, []);
    assert.deepEqual(f.notices(), []);
  });
}

test('changed task requires fresh explicit binding', t => {
  const { emit, expectQuiet, settle } = setup(t);
  const prompt = '改为只汇报风险';
  emit('input', { text: prompt });
  assert.equal(emit('before_agent_start', { messageType: 'user', prompt }), undefined);
  expectQuiet();
  emit('input', { text: '继续' });
  assert.equal(settle(), undefined);
});

test('status question preserves binding but cannot resume until continue', t => {
  const f = setup(t);
  f.emit('input', {text:'进度如何？'});
  assert.equal(f.emit('before_agent_start', {messageType:'user', prompt:'进度如何？'}), undefined);
  f.expectQuiet();
  f.emit('input', {text:'继续'});
  assert.equal(f.settle().continue, true);
});

test('stale timer input is consumed without reactivation', t => {
  const f = setup(t);
  f.scheduleFallback(); f.tick(); f.state.token = nextToken;
  assert.equal(f.emit('input', {source:'extension',text:'继续'}).action, 'handled');
  assert.equal(f.settle(), undefined);
});

test('UI cancellation and written confirmation cannot restart automatically', t => {
  const f = setup(t);
  f.emit('ui_prompt_start'); f.emit('ui_prompt_end'); f.expectQuiet();
  f.emit('swarm-loop','on demo'); f.emit('agent_start');
  f.emit('message_end', {message:{role:'assistant',stopReason:'stop',content:[{type:'text',text:'请确认操作'}]}});
  assert.equal(f.emit('agent_before_settle',{entries:[]}), undefined);
  f.emit('agent_settled'); f.tick(); assert.deepEqual(f.sent, []);
});

for (const text of ['暂停', '停止']) {
  test(`${text} disarms even if followed by 继续`, t => {
    const { emit, expectQuiet } = setup(t);
    emit('input', { text });
    emit('input', { text: '继续' });
    assert.equal(emit('before_agent_start', { messageType: 'user', prompt: '继续' }), undefined);
    expectQuiet();
  });
}
