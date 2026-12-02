"""Immutable 7-point traceable trade audit ledger."""

from __future__ import annotations

from typing import Any

from shared.models.trading import (
    ExecutionReport,
    MarketContext,
    OrderRequest,
    RiskApproval,
    TradeAuditRecord,
    TradeSignal,
)


class TradeAuditLedger:
    """Maintains complete 7-point trade traceability for accepted and rejected intents."""

    def __init__(self) -> None:
        self._records: list[TradeAuditRecord] = []
        self._by_client_order_id: dict[str, TradeAuditRecord] = {}

    def record_decision(
        self,
        *,
        order: OrderRequest,
        approval: RiskApproval,
        signal: TradeSignal | None = None,
        market_context: MarketContext | None = None,
        execution: ExecutionReport | None = None,
    ) -> TradeAuditRecord:
        ctx = market_context or (signal.market_context if signal is not None else None)
        signal_summary: dict[str, Any] = (
            {
                "source": "strategy_signal",
                "signal_id": signal.signal_id,
                "side": signal.side.value,
                "entry_price": signal.entry_price,
                "stop_loss": signal.stop_loss,
                "take_profit": signal.take_profit,
                "confidence": signal.confidence,
                "rationale": signal.rationale,
            }
            if signal is not None
            else {
                "source": "manual_order",
                "side": order.side.value,
                "requested_price": order.requested_price,
                "stop_loss": order.stop_loss,
                "take_profit": order.take_profit,
                "approved_by_user_id": order.approved_by_user_id,
            }
        )

        record = TradeAuditRecord(
            workspace_id=order.workspace_id,
            client_order_id=order.client_order_id,
            signal_summary=signal_summary,
            strategy_id=order.strategy_id,
            strategy_version=order.strategy_version,
            market_conditions=ctx.model_dump(mode="json") if ctx is not None else {},
            risk_calculation={
                "approval_id": approval.approval_id,
                "approved_lots": approval.approved_lots,
                "estimated_risk_usd": approval.estimated_risk_usd,
                "estimated_risk_pct": approval.estimated_risk_pct,
                "projected_exposure_pct": approval.projected_exposure_pct,
                "stop_loss_pips": approval.stop_loss_pips,
                "risk_reward_ratio": approval.risk_reward_ratio,
                "risk_status": approval.risk_status.value,
                "autonomy_mode": approval.autonomy_mode.value,
            },
            accepted=approval.approved,
            decision_reasons=(
                [c.message for c in approval.rule_checks if c.passed]
                if approval.approved
                else list(approval.rejection_reasons)
            ),
            execution_outcome=execution.model_dump(mode="json") if execution is not None else {},
        )
        self._records.append(record)
        self._by_client_order_id[order.client_order_id] = record
        return record

    def attach_close_outcome(
        self,
        client_order_id: str,
        *,
        close_reason: str,
        exit_price: float,
        net_pnl_usd: float | None = None,
        extra: dict[str, Any] | None = None,
    ) -> None:
        rec = self._by_client_order_id.get(client_order_id)
        if rec is None:
            return
        payload: dict[str, Any] = {
            "close_reason": close_reason,
            "exit_price": exit_price,
            "net_pnl_usd": net_pnl_usd,
        }
        if extra:
            payload.update(extra)
        rec.close_outcome = payload

    def list_records(self, workspace_id: str | None = None) -> list[TradeAuditRecord]:
        if workspace_id is None:
            return list(self._records)
        return [r for r in self._records if r.workspace_id == workspace_id]

    def get_by_client_order_id(self, client_order_id: str) -> TradeAuditRecord | None:
        return self._by_client_order_id.get(client_order_id)
