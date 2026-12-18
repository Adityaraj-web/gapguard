// /cross after a clear (owner, 2026-12-18, window 90000006): show what the chain did, never the "if it cleared now"
// preview; bid status as the chain reports it; claimed bids with their actual amounts from the Claimed event.
import { describe, expect, it } from "vitest";
import { bidOutcome, booksLine, ladderWords, type ClaimRecord } from "@/lib/crossview";

const ok = <T,>(value: T) => ({ status: "ok" as const, value });
const failed = { status: "failed" as const, error: "RPC read failed: timeout" };
const zero = ok({ collateral: 0n, spent: 0n, refund: 0n });
const claim: ClaimRecord = { collateral: 1064961610233482096n, spent: 348587797n, refund: 104799n, txHash: "0xdc9a", blockNumber: 166434503n };

describe("ladderWords", () => {
  it("before the clear: a hypothetical, worded as one", () => {
    expect(ladderWords(false)).toEqual({ header: "If it cleared now", full: "fills", partial: "fills in part", out: "does not fill" });
  });
  it("after the clear: what happened at the clear, in the past tense", () => {
    expect(ladderWords(true)).toEqual({ header: "At the clear", full: "filled", partial: "filled in part", out: "not filled" });
  });
});

describe("booksLine", () => {
  it("before the clear: active bids (activeBids counts the live book)", () => {
    expect(booksLine({ activeBids: 2n, unclaimedBids: 2n }, false)).toBe("2 active");
  });
  it("after the clear: the book at the clear and what is still unclaimed, never 'active'", () => {
    // 90000006 TSLA on chain: activeBids 1 (claim does not decrement it), unclaimedBids 0
    expect(booksLine({ activeBids: 1n, unclaimedBids: 0n }, true)).toBe("1 in the book at the clear · all claimed");
    expect(booksLine({ activeBids: 3n, unclaimedBids: 1n }, true)).toBe("3 in the book at the clear · 1 unclaimed");
  });
});

describe("bidOutcome", () => {
  it("before the clear: no fill column, the chain status only", () => {
    expect(bidOutcome({ status: 1, cleared: false, preview: zero, claim: undefined })).toEqual({ kind: "none" });
    expect(bidOutcome({ status: 2, cleared: false, preview: zero, claim: undefined })).toEqual({ kind: "none" });
  });
  it("cleared, still active: what claim will pay, from the chain's previewClaim on the stored result", () => {
    const pv = ok({ collateral: 5n, spent: 7n, refund: 1n });
    expect(bidOutcome({ status: 1, cleared: true, preview: pv, claim: undefined })).toEqual({ kind: "claimable", value: pv.value });
  });
  it("cleared, active, previewClaim failed: shown as failed, never as numbers", () => {
    expect(bidOutcome({ status: 1, cleared: true, preview: failed, claim: undefined })).toEqual({ kind: "failed", error: failed.error });
  });
  it("claimed: the actual amounts from the Claimed event, not previewClaim (which is 0/0/0 once claimed)", () => {
    expect(bidOutcome({ status: 3, cleared: true, preview: zero, claim: ok(claim) })).toEqual({ kind: "claimed", value: claim });
  });
  it("claimed but its Claimed event is not found or the read failed: said so, never zeros", () => {
    expect(bidOutcome({ status: 3, cleared: true, preview: zero, claim: ok(undefined) })).toEqual({
      kind: "failed",
      error: "claimed on chain; its Claimed event was not found in the scanned blocks",
    });
    expect(bidOutcome({ status: 3, cleared: true, preview: zero, claim: failed })).toEqual({ kind: "failed", error: failed.error });
  });
  it("withdrawn: no fill, whether or not the cross cleared", () => {
    expect(bidOutcome({ status: 2, cleared: true, preview: zero, claim: undefined })).toEqual({ kind: "withdrawn" });
  });
});
