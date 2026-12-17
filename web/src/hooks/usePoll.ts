"use client";
import { useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Poller, type PollerState, type Snapshot } from "@/lib/poller";
import { pin, readAt, type Pinned } from "@/lib/chain";
import type { Reader } from "@/lib/reads";

/** One refresh: pin the latest block, run the loader with a reader bound to that block. */
export async function snapshotOf<T>(load: (rd: Reader, p: Pinned) => Promise<T>): Promise<Snapshot<T>> {
  const p = await pin();
  const rd: Reader = (calls) => readAt(p, calls);
  const data = await load(rd, p);
  return { data, block: p.block, blockTime: p.blockTime, readAt: Date.now() };
}

/**
 * Poll a loader (intervalMs) or read once with a manual refresh (intervalMs null). Refreshes never overlap; failures
 * keep the last good snapshot (lib/poller). Paused while the tab is hidden.
 */
export function usePoll<T>(load: (rd: Reader, p: Pinned) => Promise<T>, intervalMs: number | null) {
  const poller = useMemo(
    () =>
      new Poller<T>(() => snapshotOf(load), {
        intervalMs: intervalMs ?? 15_000,
        slowMs: 12_000,
        hardTimeoutMs: 45_000,
        isHidden: () => typeof document !== "undefined" && document.hidden,
      }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [],
  );
  const state: PollerState<T> = useSyncExternalStore(
    (f) => poller.subscribe(f),
    () => poller.state(),
    () => poller.state(),
  );
  useEffect(() => {
    if (intervalMs === null) poller.tick();
    else poller.start();
    const onVis = () => {
      if (!document.hidden) poller.onVisible();
    };
    document.addEventListener("visibilitychange", onVis);
    return () => {
      poller.stop();
      document.removeEventListener("visibilitychange", onVis);
    };
  }, [poller, intervalMs]);
  return { ...state, refresh: () => poller.tick() };
}

/** Seconds on the visitor's clock, ticking once a second (for countdowns only; phases come from block time). */
export function useNow(): number {
  const [now, setNow] = useState(() => Math.floor(Date.now() / 1000));
  useEffect(() => {
    const id = setInterval(() => setNow(Math.floor(Date.now() / 1000)), 1000);
    return () => clearInterval(id);
  }, []);
  return now;
}
