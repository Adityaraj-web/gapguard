# CRE Forwarder Directory: Robinhood Chain testnet (F04 diagnostic D1)

Read 2026-12-07 from https://docs.chain.link/cre/guides/workflow/using-evm-client/forwarder-directory-ts
(HTTP 200; the page shows no "last updated" date). `py/scripts/diag_cre_forwarder.py` parses the table below.

| network | role | address |
|---|---|---|
| robinhood-testnet | mock | 0x0b93082D9b3C7C97fAcd250082899BAcf3af3885 |
| robinhood-testnet | keystone | 0x8E6E6A1f2B2D4dF503bfd67951CF28F27BF3AF19 |
| ethereum-testnet-sepolia | mock | 0x15fC6ae953E024d975e77382eEeC56A9101f9F88 |
| ethereum-testnet-sepolia | keystone | 0xF8344CFd5c43616a4366C34E3EEE75af79a74482 |

- "mock" = MockKeystoneForwarder (Simulation Forwarders section; used by `cre workflow simulate --broadcast`).
- "keystone" = KeystoneForwarder (Production Forwarders section; deployed workflows).
- The page lists no chain selectors. The selector comes from `research/spike/data/cre_supported_chains.json`
  (`cre workflow supported-chains --output json`, CLI v1.42.0, 2026-12-04).
- Sepolia rows are a control: the docs' consumer-contract guide uses the same two Sepolia addresses.
