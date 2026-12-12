// CRE chain selector names used by the workflow and their selectors. Checked in tests against the SDK's
// EVMClient.SUPPORTED_CHAIN_SELECTORS (@chainlink/cre-sdk 1.25.0) and docs/CONTEXT.md (46630: 2032988798112970440).
export const CHAIN_SELECTORS: Record<string, bigint> = {
  "robinhood-testnet": 2032988798112970440n,
  "ethereum-mainnet-base-1": 15971525489660198786n,
};

export function selectorOf(name: string): bigint {
  const s = CHAIN_SELECTORS[name];
  if (s === undefined) throw new Error(`unknown chain ${name}`);
  return s;
}
