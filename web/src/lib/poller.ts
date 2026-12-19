// Polling without overlap (F10 plan §5, checkpoint-1 instructions). Framework-free; hooks/usePoll wraps it.
// - A tick while a refresh is in flight is skipped (counted), so refreshes never overlap.
// - No refresh while the tab is hidden; one immediately when it becomes visible again.
// - A failed refresh keeps the last good snapshot untouched (its own block and read time) and records
//   { at, message } for a visible "refresh failed at <time>" note. A refresh slower than slowMs records the same note
//   while it is still running; one slower than hardTimeoutMs is aborted and counts as failed.
// - A rate-limit answer (429) backs off: no request before backoffUntil, 2 × interval doubling per 429, max 120 s.
import { errorText } from "./state";

export interface Snapshot<T> {
  data: T;
  block: bigint; // every value in data was read at this block
  blockTime: number; // that block's timestamp (s)
  readAt: number; // local ms when the read finished
}

export interface PollerState<T> {
  last: Snapshot<T> | null;
  failure: { at: number; message: string } | null;
  inFlight: boolean;
  skipped: number;
  backoffUntil: number; // ms; 0 = none
}

const RATE_LIMITED = /\b429\b|rate.?limit|too many requests/i;
const MAX_BACKOFF_MS = 120_000;

export interface PollerOptions {
  intervalMs: number;
  slowMs: number;
  hardTimeoutMs?: number;
  isHidden: () => boolean;
}

export class Poller<T> {
  private s: PollerState<T> = { last: null, failure: null, inFlight: false, skipped: 0, backoffUntil: 0 };
  private timer: ReturnType<typeof setInterval> | null = null;
  private listeners = new Set<() => void>();
  private backoffMs = 0;

  constructor(
    private readonly fetcher: (signal: AbortSignal) => Promise<Snapshot<T>>,
    private readonly o: PollerOptions,
  ) {}

  state(): PollerState<T> {
    return this.s;
  }

  subscribe(f: () => void): () => void {
    this.listeners.add(f);
    return () => this.listeners.delete(f);
  }

  private set(p: Partial<PollerState<T>>) {
    this.s = { ...this.s, ...p };
    for (const f of this.listeners) f();
  }

  start() {
    if (this.timer) return;
    this.tick();
    this.timer = setInterval(() => this.tick(), this.o.intervalMs);
  }

  stop() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  onVisible() {
    this.tick();
  }

  /** Start a refresh unless one is in flight (skipped) or the tab is hidden. */
  tick() {
    if (this.o.isHidden()) return;
    if (this.s.backoffUntil && Date.now() < this.s.backoffUntil) return;
    if (this.s.inFlight) {
      this.set({ skipped: this.s.skipped + 1 });
      return;
    }
    this.set({ inFlight: true });
    const ac = new AbortController();
    const hard = this.o.hardTimeoutMs ?? 30_000;
    let done = false;
    const slow = setTimeout(() => {
      if (!done) this.set({ failure: { at: Date.now(), message: `no answer after ${this.o.slowMs / 1000} s` } });
    }, this.o.slowMs);
    const kill = setTimeout(() => {
      if (done) return;
      done = true;
      ac.abort();
      clearTimeout(slow);
      this.set({ inFlight: false, failure: { at: Date.now(), message: `no answer after ${hard / 1000} s; aborted` } });
    }, hard);
    this.fetcher(ac.signal).then(
      (snap) => {
        if (done) return;
        done = true;
        clearTimeout(slow);
        clearTimeout(kill);
        this.backoffMs = 0;
        this.set({ inFlight: false, last: snap, failure: null, backoffUntil: 0 });
      },
      (e) => {
        if (done) return;
        done = true;
        clearTimeout(slow);
        clearTimeout(kill);
        const message = errorText(e);
        let backoffUntil = 0;
        if (RATE_LIMITED.test(message)) {
          this.backoffMs = Math.min(MAX_BACKOFF_MS, this.backoffMs ? this.backoffMs * 2 : 2 * this.o.intervalMs);
          backoffUntil = Date.now() + this.backoffMs;
        }
        this.set({ inFlight: false, failure: { at: Date.now(), message }, backoffUntil });
      },
    );
  }
}
