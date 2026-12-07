// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// Shared types for Gapguard F04. Encodings are fixed: F07 builds the same bytes (docs/specs/F04-plan.md §4).

/// One scheduled closure. closureId = yyyymmdd of d_prev; times are unix seconds (UTC) from
/// py/schedule/closures_upcoming.json (freeze_utc, resume_utc, cross_ends_utc).
/// Invariants: freezeStart < resumeAt < crossEndsAt; windows strictly ordered and non-overlapping.
struct Window {
    uint64 closureId;
    uint64 freezeStart;
    uint64 resumeAt;
    uint64 crossEndsAt;
}

/// One band in a BAND report (kind 1). Prices have 8 decimals.
/// mode: 0 NORMAL, 1 STRESS. checkpoint: 0 freeze, 1 mid, 2 late, 3 resume, 255 fallback-only.
/// Invariants (F04 §3, amended 2026-12-07): scheduled closureId, anchor > 0, fallbackLo > 0, 0 < lo < hi.
struct BandUpdate {
    address asset;
    uint64 closureId;
    uint256 anchor;
    uint256 lo;
    uint256 hi;
    uint256 fallbackLo;
    uint8 mode;
    uint8 checkpoint;
    bool signalUsed;
}

/// A stored band: the update as reported plus the time it was stored.
struct Band {
    uint256 anchor;
    uint256 lo;
    uint256 hi;
    uint256 fallbackLo;
    uint64 updatedAt;
    uint8 mode;
    uint8 checkpoint;
    bool signalUsed;
}

enum Phase {
    OPEN,
    FROZEN,
    RESUMING
}

enum RiskLevel {
    NORMAL,
    STRESS,
    PAUSED
}

struct Quote {
    Phase phase;
    uint256 price;
    uint256 borrowPrice;
    uint256 liquidationPrice;
    RiskLevel riskLevel;
    uint64 closureId;
    uint64 bandUpdatedAt;
    bool stale;
}
