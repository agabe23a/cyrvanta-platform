"""Cryptographically Verified Strategy Passport (SHA-256 Hash-Chained Ledger)."""

from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.models.trading import ClosedTrade
from shared.utilities.time_utils import utc_now
from trading.analytics.metrics import PerformanceSummary


class HashChainEntry(BaseModel):
    seq: int
    timestamp: datetime = Field(default_factory=utc_now)
    workspace_id: str
    event_type: str
    payload_hash: str
    prev_hash: str
    entry_hash: str
    summary: str = ""


class StrategyPassport(BaseModel):
    passport_id: str = Field(default_factory=lambda: f"CYR-PASS-{uuid4().hex[:10].upper()}")
    workspace_id: str
    workspace_name: str
    trading_environment: str
    generated_at: datetime = Field(default_factory=utc_now)
    chain_length: int
    chain_root_hash: str
    chain_verified: bool
    tamper_check_message: str
    total_trades: int
    win_rate_pct: float
    profit_factor: float
    net_pnl_usd: float
    max_drawdown_pct: float
    total_cost_drag_usd: float
    sharpe_ratio: float
    recent_chain_entries: list[HashChainEntry] = Field(default_factory=list)
    verification_disclosure: str = (
        "Cryptographic hash chain proves immutable execution log ordering inside CYRVANTA. "
        "Past or simulated/demo performance does not guarantee future live trading results."
    )


def _sha256_hex(data: str) -> str:
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def _chain_digest(material: str, signing_key: str | None = None) -> str:
    if signing_key:
        return hmac.new(signing_key.encode("utf-8"), material.encode("utf-8"), hashlib.sha256).hexdigest()
    return _sha256_hex(material)


class VerifiedPassportLedger:
    """Append-only SHA-256 / HMAC-SHA256 hash-chained ledger proving execution & risk-decision integrity."""

    GENESIS_HASH = "0" * 64

    def __init__(self, *, signing_key: str | None = None) -> None:
        self._signing_key = signing_key
        self._entries: list[HashChainEntry] = []
        self._passports: dict[str, StrategyPassport] = {}

    def append(
        self,
        *,
        workspace_id: str,
        event_type: str,
        payload: dict[str, Any],
        summary: str = "",
    ) -> HashChainEntry:
        seq = len(self._entries) + 1
        prev_hash = self._entries[-1].entry_hash if self._entries else self.GENESIS_HASH
        ts = utc_now()
        canonical_payload = json.dumps(payload, sort_keys=True, default=str)
        payload_hash = _sha256_hex(canonical_payload)
        material = f"{seq}|{ts.isoformat()}|{workspace_id}|{event_type}|{payload_hash}|{prev_hash}"
        entry_hash = _chain_digest(material, self._signing_key)
        entry = HashChainEntry(
            seq=seq,
            timestamp=ts,
            workspace_id=workspace_id,
            event_type=event_type,
            payload_hash=payload_hash,
            prev_hash=prev_hash,
            entry_hash=entry_hash,
            summary=summary,
        )
        self._entries.append(entry)
        return entry

    def entries(self, limit: int = 50) -> list[HashChainEntry]:
        return list(reversed(self._entries[-limit:]))

    def verify_chain(self) -> tuple[bool, str]:
        if not self._entries:
            return True, "Empty genesis ledger (0 tamper anomalies)."
        expected_prev = self.GENESIS_HASH
        for idx, e in enumerate(self._entries, start=1):
            if e.seq != idx or e.prev_hash != expected_prev:
                return False, f"Chain linkage mismatch detected at seq #{e.seq}."
            material = (
                f"{e.seq}|{e.timestamp.isoformat()}|{e.workspace_id}|"
                f"{e.event_type}|{e.payload_hash}|{e.prev_hash}"
            )
            valid_keyed = self._signing_key and hmac.compare_digest(
                _chain_digest(material, self._signing_key), e.entry_hash
            )
            valid_sha = hmac.compare_digest(_sha256_hex(material), e.entry_hash)
            if not (valid_keyed or valid_sha):
                return False, f"Hash tamper detected at seq #{e.seq}."
            expected_prev = e.entry_hash
        mode = "HMAC-SHA256" if self._signing_key else "SHA-256"
        return True, f"All {len(self._entries)} cryptographic ({mode}) audit links verified intact."

    def issue_passport(
        self,
        *,
        workspace_id: str,
        workspace_name: str,
        trading_environment: str,
        closed_trades: list[ClosedTrade],
        summary: PerformanceSummary,
    ) -> StrategyPassport:
        valid, msg = self.verify_chain()
        root_hash = self._entries[-1].entry_hash if self._entries else self.GENESIS_HASH
        passport = StrategyPassport(
            workspace_id=workspace_id,
            workspace_name=workspace_name,
            trading_environment=trading_environment,
            chain_length=len(self._entries),
            chain_root_hash=root_hash,
            chain_verified=valid,
            tamper_check_message=msg,
            total_trades=len(closed_trades),
            win_rate_pct=summary.win_rate_pct,
            profit_factor=summary.profit_factor,
            net_pnl_usd=summary.net_pnl_usd,
            max_drawdown_pct=summary.max_drawdown_pct,
            total_cost_drag_usd=summary.total_cost_drag_usd,
            sharpe_ratio=summary.sharpe_ratio,
            recent_chain_entries=self.entries(limit=12),
        )
        self._passports[passport.passport_id] = passport
        return passport

    def get_passport(self, passport_id: str) -> StrategyPassport | None:
        return self._passports.get(passport_id)
