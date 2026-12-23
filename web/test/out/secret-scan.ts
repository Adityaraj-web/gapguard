// The 32-byte hex rule of the secret scan (A9, amended by D-028): a bare 32-byte hex in out/ is accepted when it is on
// the owner-reviewed allowlist, or when it is exactly the hash of a transaction in one of the three runs the F10b pages
// show. Anything else fails.
export const TX_RUNS = ["2020-03-13", "2025-04-04", "f10-acceptance-2025-04-04"] as const;
export const txsPath = (run: string) => `py/demo/runs/testnet/${run}/txs.json`;

export const norm = (h: string): string => h.toLowerCase().replace(/^0x/, "");

/** The `hash` fields of a txs.json, and nothing else in it. */
export function txHashes(txsJson: string): string[] {
  return (JSON.parse(txsJson) as { hash: string }[]).map(({ hash }) => {
    if (!/^0x[0-9a-f]{64}$/.test(hash)) throw new Error(`txs.json: not a transaction hash: ${hash}`);
    return norm(hash);
  });
}

export const unexplained = (found: Iterable<string>, allow: ReadonlySet<string>, txs: ReadonlySet<string>): string[] =>
  [...found].filter((h) => !allow.has(norm(h)) && !txs.has(norm(h)));
