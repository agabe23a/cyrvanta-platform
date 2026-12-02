"""Controlled Read-Only AI Market Analyst — strictly advisory, tenant-scoped & source-traceable.

ARCHITECTURAL SAFETY INVARIANT:
This module holds ZERO references to ExecutionEngine, BrokerAdapter, RiskEngine mutators,
or credential storage. It cannot modify hard risk limits, override execution controls,
submit orders, touch credentials, or read another tenant's workspace.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.models.trading import (
    AccountSnapshot,
    ClosedTrade,
    MarketContext,
    TradeAuditRecord,
)
from shared.utilities.time_utils import utc_now


class AnalystSourceFact(BaseModel):
    source: str
    metric: str
    value: Any


class AnalystResponse(BaseModel):
    """Structured AI Analyst output separating verified telemetry from generated interpretation."""

    report_id: str = Field(default_factory=lambda: str(uuid4()))
    workspace_id: str
    question: str
    generated_at: datetime = Field(default_factory=utc_now)
    read_only_enforced: bool = True
    can_execute_or_modify_risk: bool = False
    verified_facts: list[AnalystSourceFact] = Field(default_factory=list)
    generated_interpretation: str
    sections: list[dict[str, Any]] = Field(default_factory=list)
    caution_notice: str = (
        "Generated interpretations are advisory research commentary derived from verified "
        "workspace data. They do NOT constitute financial advice and cannot trigger execution."
    )


class AIMarketAnalyst:
    """Read-only research analyst explaining regimes, events, rejections, and trading history."""

    def analyze_query(
        self,
        *,
        workspace_id: str,
        question: str,
        account: AccountSnapshot,
        market_context: MarketContext,
        economic_events: list[dict[str, Any]],
        radar_summary: dict[str, Any],
        audit_records: list[TradeAuditRecord],
        closed_trades: list[ClosedTrade],
        strategies: list[dict[str, Any]],
    ) -> AnalystResponse:
        q = question.strip()
        ql = q.lower()

        # Verify strict tenant boundary on incoming snapshots
        if account.workspace_id != workspace_id:
            raise PermissionError("AI Analyst tenant isolation check failed.")
        scoped_audits = [r for r in audit_records if r.workspace_id == workspace_id]

        facts: list[AnalystSourceFact] = [
            AnalystSourceFact(
                source="market_intelligence",
                metric=f"{market_context.symbol}_regime",
                value=market_context.regime.value,
            ),
            AnalystSourceFact(
                source="market_intelligence",
                metric=f"{market_context.symbol}_h4_bias",
                value=f"{market_context.h4_bias} (ADX {market_context.h4_adx:.1f})",
            ),
            AnalystSourceFact(
                source="market_intelligence",
                metric=f"{market_context.symbol}_m15_rsi_atr",
                value=f"RSI {market_context.m15_rsi:.1f}, ATR {market_context.m15_atr:.5f}",
            ),
            AnalystSourceFact(
                source="portfolio_snapshot",
                metric="equity_and_drawdown",
                value=(
                    f"${account.equity_usd:,.2f} "
                    f"(DD {account.drawdown_pct:.2f}%, Daily P/L ${account.daily_pnl_usd:+.2f})"
                ),
            ),
            AnalystSourceFact(
                source="cyrvanta_radar",
                metric="opportunities_detected",
                value=radar_summary.get("opportunities_count", 0),
            ),
        ]

        sections: list[dict[str, Any]] = []
        interp_parts: list[str] = []

        # 1. Market conditions & anomalies
        if any(
            k in ql
            for k in ("market", "regime", "trend", "eurusd", "condition", "report", "abnormal", "anomal")
        ):
            anomalies = radar_summary.get("anomalies_detected", [])
            interp_parts.append(
                f"{market_context.symbol} is currently classified as `{market_context.regime.value}` "
                f"with an H4 `{market_context.h4_bias}` context (ADX {market_context.h4_adx:.1f}) "
                f"and M15 RSI at {market_context.m15_rsi:.1f}."
            )
            if anomalies:
                facts.append(AnalystSourceFact(source="cyrvanta_radar", metric="anomalies", value=anomalies))
                interp_parts.append(
                    f"Abnormal price behavior was flagged on {len(anomalies)} instrument(s); "
                    "elevated spread/slippage vigilance is advisable."
                )
            sections.append(
                {
                    "title": "Market Regime Assessment",
                    "type": "interpretation",
                    "content": market_context.notes,
                }
            )

        # 2. Economic calendar impact
        if any(k in ql for k in ("economic", "calendar", "news", "cpi", "fed", "ecb", "event", "report")):
            high_events = [e for e in economic_events if e.get("impact") == "high"][:4]
            facts.append(
                AnalystSourceFact(
                    source="economic_calendar",
                    metric="high_impact_events_upcoming",
                    value=[f"{e.get('currency')} {e.get('title')}" for e in high_events],
                )
            )
            if high_events:
                titles = "; ".join(f"{e['currency']} {e['title']}" for e in high_events)
                interp_parts.append(
                    f"Key upcoming high-impact macroeconomic releases include: {titles}. "
                    "Pre/post-event blackout protections can suppress fresh entries during release windows."
                )
            else:
                interp_parts.append(
                    "No high-impact economic releases are currently flagged in the active window."
                )
            sections.append(
                {
                    "title": "Macro Event Exposure",
                    "type": "verified_calendar_summary",
                    "events": high_events,
                }
            )

        # 3. Rejected opportunities & Risk Engine decisions
        if any(k in ql for k in ("reject", "risk", "block", "why", "decision", "audit", "report")):
            rejected = [r for r in scoped_audits if not r.accepted]
            accepted = [r for r in scoped_audits if r.accepted]
            facts.append(
                AnalystSourceFact(
                    source="trade_audit_ledger",
                    metric="decisions_accepted_vs_rejected",
                    value={"accepted": len(accepted), "rejected": len(rejected)},
                )
            )
            if rejected:
                top_reasons = [r.decision_reasons[0] for r in rejected[-3:] if r.decision_reasons]
                interp_parts.append(
                    f"The deterministic Risk Engine rejected {len(rejected)} trade intent(s). "
                    f"Most recent rejection grounds: {', '.join(top_reasons)}."
                )
            else:
                interp_parts.append(
                    f"Recorded {len(accepted)} risk-approved decision(s) and 0 rejections in this session."
                )
            sections.append(
                {
                    "title": "Risk & Decision Audit Attribution",
                    "type": "audit_summary",
                    "accepted_count": len(accepted),
                    "rejected_count": len(rejected),
                }
            )

        # 4. Strategy comparison & trading history
        if any(k in ql for k in ("strateg", "history", "journal", "trade", "win", "perform", "report")):
            active_strats = [s["strategy_id"] for s in strategies if s.get("enabled")]
            facts.append(
                AnalystSourceFact(
                    source="strategy_registry",
                    metric="active_strategies",
                    value=active_strats,
                )
            )
            total_closed = len(closed_trades)
            net_pnl = round(sum(t.net_pnl_usd for t in closed_trades), 2)
            wins = sum(1 for t in closed_trades if t.net_pnl_usd > 0)
            wr = round((wins / total_closed) * 100.0, 1) if total_closed > 0 else 0.0
            facts.append(
                AnalystSourceFact(
                    source="trading_journal",
                    metric="closed_trade_history",
                    value={"count": total_closed, "win_rate_pct": wr, "net_pnl_usd": net_pnl},
                )
            )
            if total_closed > 0:
                interp_parts.append(
                    f"Across {total_closed} closed demo trade(s), net P/L after costs is ${net_pnl:+.2f} "
                    f"with a {wr:.1f}% win rate. Active strategies: {', '.join(active_strats)}."
                )
            else:
                interp_parts.append(
                    f"No closed trades are recorded in this workspace yet. Active strategies ready for "
                    f"research/validation: {', '.join(active_strats)}."
                )
            sections.append(
                {
                    "title": "Strategy & History Summary",
                    "type": "history_summary",
                    "closed_trades": total_closed,
                    "net_pnl_usd": net_pnl,
                }
            )

        # Fallback comprehensive briefing if query was general
        if not interp_parts:
            opp_cnt = radar_summary.get("opportunities_count", 0)
            interp_parts.append(
                f"Demo equity is ${account.equity_usd:,.2f} (DD {account.drawdown_pct:.2f}%). "
                f"{market_context.symbol} is in `{market_context.regime.value}` regime "
                f"(H4 {market_context.h4_bias}, ADX {market_context.h4_adx:.1f}). "
                f"CYRVANTA Radar currently lists {opp_cnt} validated signal(s). "
                "Ask about regimes, rejected trades, economic events, or strategy history."
            )

        return AnalystResponse(
            workspace_id=workspace_id,
            question=q,
            verified_facts=facts,
            generated_interpretation=" ".join(interp_parts),
            sections=sections,
        )
