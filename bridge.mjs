// Pi adapter for an explicitly armed trusted local outer journal. No daemon.
import { execFileSync } from 'node:child_process';
import { join } from 'node:path';
import { lstatSync, writeFileSync } from 'node:fs';
import { createWatch } from './watch.mjs';

const exists = path => !!lstatSync(path, { throwIfNoEntry: false });
const hex = /^[a-f0-9]{64}$/;
const task = /^[a-z][a-z0-9_-]{0,39}$/;

export function install(pi, { python, script, session, alias, readState, timers }) {
  let ctx, binding, waiting = false, running = false, suspended = false, result;
  // Survives off(): a queued extension input cannot be recalled or tagged.
  let inFlight;
  const read = () => {
    const root = binding.root;
    const state = readState ? readState(root) : JSON.parse(execFileSync(python,
      ['-I', '-B', '-X', 'utf8', script, root, 'view'],
      { encoding: 'utf8', windowsHide: true, timeout: 5000, stdio: ['ignore', 'pipe', 'ignore'] }));
    if (!hex.test(state.generation) || (binding.generation && binding.generation !== state.generation) ||
        !hex.test(state.token) || !task.test(state.task)) throw Error('invalid journal');
    return state;
  };
  function permitted() {
    try {
      return binding && ctx.mode === 'tui' && ctx.cwd === binding.cwd &&
        ctx.sessionManager.getSessionId() === binding.session && ctx.model?.provider === 'openai' &&
        ctx.model.id === 'gpt-6.3-astra' && !suspended && !waiting && !ctx.hasPendingMessages() &&
        ctx.ui.getEditorText() === '' && ![join(binding.root, 'STOP'), ...[
          'STOP', 'artifacts/STOP', 'artifacts/Continue30/STOP', 'artifacts/Swarm2/STOP',
          'artifacts/Swarm2/MAX.PAUSE', 'artifacts/Swarm2/MAX.inflight',
        ].map(p => join(ctx.cwd, p))].some(exists);
    } catch { return false; }
  }
  function authorized(snapshot) {
    if (!permitted() || snapshot.decision !== 'CONTINUE') return false;
    const now = read();
    return now.task === snapshot.task && now.token === snapshot.token &&
      now.generation === snapshot.generation && now.decision === 'CONTINUE';
  }
  function consume(snapshot, lane) {
    if (inFlight || !authorized(snapshot)) return false;
    const path = join(binding.root, `notice-${snapshot.token}`);
    if (exists(path)) return false;
    writeFileSync(path, `${binding.session}:${lane}`, { flag: 'wx' });
    return true;
  }
  function instruction(s) {
    return `仅续接已授权的 Swarm 合同 artifacts/Swarm2/${binding.key}/outer，任务 ${s.task}。` +
      '先核对 outer.py status、在途进程、领取记录和用户最新要求。不得重派、扩大权限、重放操作或启动其他项目。';
  }
  const watch = createWatch({ read, timers, allowed: () => !inFlight && permitted() && !running && ctx.isIdle(),
    send(s) {
      // Watch retains task/token only; read() pins every read to the armed generation.
      const snapshot = { ...s, generation: binding.generation };
      if (consume(snapshot, 'timer')) {
        inFlight = { binding, snapshot };
        pi.sendUserMessage('继续');
      }
    } });
  function off() {
    watch.stop(); binding = null; running = suspended = false; result = undefined;
  }
  const command = { description: 'Swarm 当前会话绑定：on <项目代号> | off | status',
    handler(args, c) {
      const text = args.trim();
      if (text === 'off') off();
      else if (text.startsWith('on ')) {
        const key = text.slice(3);
        if (!/^[a-zA-Z][a-zA-Z0-9_-]{0,39}$/.test(key) || !c.isIdle() || !c.sessionManager.getSessionId() ||
            (session && c.sessionManager.getSessionId() !== session)) return c.ui.notify('范围不符', 'warning');
        off(); ctx = c;
        binding = { key, session: c.sessionManager.getSessionId(), cwd: c.cwd,
          root: join(c.cwd, 'artifacts', 'Swarm2', key, 'outer') };
        try {
          if (!permitted()) throw Error();
          const s = read();
          if (s.decision !== 'CONTINUE') throw Error();
          binding.generation = s.generation;
          watch.arm();
        } catch { off(); return c.ui.notify('未启用：合同不可续接或范围不符', 'warning'); }
      } else if (text && text !== 'status') return c.ui.notify('/swarm-loop on <项目代号> | off | status');
      c.ui.notify('Swarm ' + JSON.stringify({ ...watch.status(), key: binding?.key, suspended }));
    } };
  pi.registerCommand('swarm-loop', command);
  if (alias) pi.registerCommand(alias, command);
  pi.on('input', (e,c) => {
    if (inFlight && e.source === 'extension' && e.text === '继续') {
      const sent = inFlight;
      inFlight = undefined;
      if (binding !== sent.binding) return { action: 'handled' };
      ctx = c;
      try {
        if (!e.images?.length && !running && authorized(sent.snapshot)) return watch.suspend();
      } catch { /* unreadable journal: reject the queued input */ }
      off();
      return { action: 'handled' };
    }
    if (!binding) return;
    ctx = c; watch.suspend();
    const text = e.text?.trim() || '';
    if (e.images?.length || /暂停|停止|停下|别继续|取消|不要继续|先停|\bstop\b/i.test(text)) return off();
    if (e.source === 'extension') {
      off();
      if (text === '继续') return { action: 'handled' };
      return; // Do not suppress other extensions' unrelated prompts.
    }
    if (/^(进度如何|现在进度如何|进展如何)[？?。！!]?$/u.test(text)) { suspended = true; return; }
    if (!/^继续[。！!]?$/u.test(text)) return off();
    suspended = false;
  });
  pi.on('before_agent_start', (e,c) => {
    if (!binding) return;
    ctx = c;
    if (suspended) return;
    if (e.messageType !== 'user' || e.images?.length || !/^继续[。！!]?$/u.test(e.prompt?.trim() || '')) return off();
    if (permitted()) {
      try {
        const s = read();
        if (s.decision === 'CONTINUE') return {message: {customType:'swarm-scope', display:false, content:instruction(s)}};
      } catch { off(); }
    }
  });
  pi.on('agent_start', (_,c) => { ctx = c; running = true; result = undefined; watch.busy(); });
  pi.on('message_end', e => {
    if (e.message.role !== 'assistant') return;
    result = e.message;
    if (binding && result.stopReason === 'stop' && result.content?.some(b => b.type === 'text' &&
        /请(?:你|您)?(?:确认|授权|批准)|等待(?:用户|你|您)|需要(?:你|您)确认|[?？]\s*$/u.test(b.text))) off();
  });
  pi.on('agent_before_settle', (e,c) => {
    ctx = c;
    if (!running || !permitted() || result?.stopReason !== 'stop') return;
    try {
      const s = read();
      if (consume(s, 'immediate')) return { entries: [...e.entries, {
        type:'custom_message', customType:'swarm-continue', display:false, content:instruction(s),
      }], continue:true };
    } catch { off(); }
  });
  pi.on('agent_settled', (e,c) => {
    ctx = c; running = false;
    if (!binding) return;
    if (e.aborted || !result || !['stop','length'].includes(result.stopReason) &&
        !(result.stopReason === 'error' && !/401|403|429|quota|billing|permission|cancel|abort/i.test(result.errorMessage || '') &&
          /ECONNRESET|ETIMEDOUT|UND_ERR_|connection error|fetch failed|\b50[234]\b/i.test(result.errorMessage || ''))) return off();
    if (!suspended) watch.settled(true);
  });
  pi.on('ui_prompt_start', () => { waiting = true; off(); });
  pi.on('ui_prompt_end', () => { waiting = false; });
  for (const name of ['session_shutdown','session_before_switch','session_before_fork','session_before_tree','model_select','user_bash'])
    pi.on(name, off);
}
