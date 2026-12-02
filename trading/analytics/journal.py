"""Trading Intelligence Journal — searchable 7-point timeline, replay narrative & attribution."""

from __future__ import annotations

from typing import Any

from shared.models.trading import ClosedTrade, TradeAuditRecord


class TradingIntelligenceJournal:
    """Enriches closed trades with full audit timelines, filtering, replay steps, and attribution."""

    def build_enriched_entries(
        self,
        trades: list[ClosedTrade],
        audit_records: list[TradeAuditRecord],
        *,
        symbol: str | None = None,
        strategy_id: str | None = None,
        regime: str | None = None,
        outcome: str | None = None,  # "win" | "loss"
        query: str | None = None,
    ) -> dict[str, Any]:
        audit_by_order = {r.client_order_id: r for r in audit_records}
        entries: list[dict[str, Any]] = []

        for t in trades:
            audit = audit_by_order.get(t.client_order_id)
            detected_regime = (
                str(audit.market_conditions.get("regime", "unknown"))
                if audit and audit.market_conditions
                else "unknown"
            )
            if symbol and t.symbol.upper() != symbol.upper():
                continue
            if strategy_id and t.strategy_id != strategy_id:
                continue
            if regime and detected_regime != regime:
                continue
            if outcome == "win" and t.net_pnl_usd <= 0:
                continue
            if outcome == "loss" and t.net_pnl_usd >= 0:
                continue

            timeline = [
                {
                    "step": 1,
                    "stage": "Signal & Strategy",
                    "detail": (
                        audit.signal_summary.get("rationale")
                        if audit and audit.signal_summary.get("rationale")
                        else f"{t.strategy_id} v{t.strategy_version} {t.side.value.upper()} on {t.symbol}"
                    ),
                },
                {
                    "step": 2,
                    "stage": "Market Regime Snapshot",
                    "detail": f"Regime: {detected_regime}",
                },
                {
                    "step": 3,
                    "stage": "Risk Calculation",
                    "detail": (
                        f"Risk {audit.risk_calculation.get('estimated_risk_pct', 0)}% "
                        f"(${audit.risk_calculation.get('estimated_risk_usd', 0)}), "
                        f"Lots {t.volume_lots}"
                        if audit
                        else f"Volume {t.volume_lots} lots"
                    ),
                },
                {
                    "step": 4,
                    "stage": "Order Execution & Slippage",
                    "detail": (
                        f"Filled at {t.entry_price} (slippage {t.slippage_pips:+.2f} pips, "
                        f"commission ${t.commission_usd:.2f})"
                    ),
                },
                {
                    "step": 5,
                    "stage": "Exit & Final Result",
                    "detail": (
                        f"Closed at {t.exit_price} via {t.close_reason}; "
                        f"Net P/L ${t.net_pnl_usd:+.2f} ({t.r_multiple:+.2f}R)"
                    ),
                },
            ]

            entry = {
                **t.model_dump(mode="json"),
                "market_regime": detected_regime,
                "audit_id": audit.audit_id if audit else None,
                "risk_calculation": audit.risk_calculation if audit else {},
                "replay_timeline": timeline,
            }

            if query:
                ql = query.lower()
                blob = f"{t.symbol} {t.strategy_id} {t.close_reason} {detected_regime}".lower()
                if ql not in blob:
                    continue

            entries.append(entry)

        # Performance attribution by strategy, symbol, and regime
        by_strategy: dict[str, dict[str, Any]] = {}
        by_symbol: dict[str, dict[str, Any]] = {}
        by_regime: dict[str, dict[str, Any]] = {}

        for e in entries:
            pnl = float(e["net_pnl_usd"])
            is_win = pnl > 0
            for bucket, key in (
                (by_strategy, e["strategy_id"]),
                (by_symbol, e["symbol"]),
                (by_regime, e["market_regime"]),
            ):
                agg = bucket.setdefault(key, {"trades": 0, "wins": 0, "net_pnl_usd": 0.0})
                agg["trades"] += 1
                if is_win:
                    agg["wins"] += 1
                agg["net_pnl_usd"] = round(agg["net_pnl_usd"] + pnl, 2)

        for bucket in (by_strategy, by_symbol, by_regime):
            for agg in bucket.values():
                agg["win_rate_pct"] = (
                    round((agg["wins"] / agg["trades"]) * 100.0, 1) if agg["trades"] > 0 else 0.0
                )

        return {
            "count": len(entries),
            "entries": entries,
            "attribution": {
                "by_strategy": by_strategy,
                "by_symbol": by_symbol,
                "by_regime": by_regime,
            },
        }
