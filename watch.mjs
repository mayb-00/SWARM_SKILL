const tokenPattern = /^[0-9a-f]{64}$/;
const taskPattern = /^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/;

function same(a, b) {
  return a && b && a.token === b.token && a.task === b.task;
}

export function createWatch({ read, send, allowed, delay = 1800000, timers = globalThis }) {
  let enabled = false;
  let pending = null;
  const sent = new Set();

  function snapshot() {
    try {
      if (allowed() !== true) return null;
      const { decision, token, task } = read();
      if (decision !== 'CONTINUE' || typeof token !== 'string' || !tokenPattern.test(token) ||
          typeof task !== 'string' || !taskPattern.test(task) || sent.has(token)) return null;
      return { decision, token, task };
    } catch {
      return null;
    }
  }

  function cancel() {
    const job = pending;
    pending = null; // Invalidate even a callback already queued by the timer.
    if (job) {
      try { timers.clearTimeout(job.id); } catch { /* stale callbacks are inert */ }
    }
  }

  function expire(job) {
    if (pending !== job) return;
    const current = snapshot();
    if (pending !== job) return;
    pending = null;
    if (!same(job.snapshot, current)) return;
    // Delivery may have succeeded even if send throws. Never retry the token.
    sent.add(current.token);
    try { send(current); } catch { /* one attempt only */ }
  }

  function schedule() {
    if (!enabled) return;
    const next = snapshot();
    if (same(pending?.snapshot, next)) return; // Duplicate settlement: keep the deadline.
    cancel();
    if (!enabled || !next) return;
    const job = { snapshot: next };
    pending = job;
    try {
      job.id = timers.setTimeout(() => expire(job), delay);
    } catch {
      if (pending === job) pending = null;
    }
  }

  function stop() {
    enabled = false;
    cancel();
  }

  return {
    arm() { enabled = true; schedule(); },
    stop,
    busy: cancel,
    settled(ok) { if (ok === true) schedule(); else stop(); },
    suspend: cancel,
    status() { return { enabled, scheduled: pending !== null }; },
  };
}
