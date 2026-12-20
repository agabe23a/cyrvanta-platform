"""Institutional Portfolio Intelligence & Risk-Budget Capital Allocation Engine (Section 6).

Provides:
- Portfolio-level risk budgeting (total open SL risk budget & drawdown-aware scaling)
- Strategy-level capital allocation using shrinkage-stabilized inverse-volatility / risk-parity weights
- Concentration caps across strategies and instruments
- Correlation-aware sizing multipliers
- Dynamic rebalancing drift diagnostics
- Timestamped, auditable AllocationDecisionRecord connected to ExecutionEngine
"""

from __future__ import annotations

from collections import deque
from datetime import datetime
from typing import Any
from uuid import uuid4

import numpy as np
from pydantic import BaseModel, Field

from shared.models.trading import AccountSnapshot, ClosedTrade, OrderRequest
from shared.utilities.time_utils import utc_now
from trading.portfolio.manager import PortfolioManager


class PortfolioAllocationConfig(BaseModel):
    enabled: bool = True
    portfolio_risk_budget_pct: float = Field(default=4.0, gt=0.5, le=20.0)
    max_strategy_risk_share_pct: float = Field(default=45.0, ge=15.0, le=100.0)
    max_instrument_risk_share_pct: float = Field(default=40.0, ge=15.0, le=100.0)
    shrinkage_to_equal_weight: float = Field(default=0.35, ge=0.0, le=1.0)
    rebalance_drift_threshold_pct: float = Field(default=10.0, ge=2.0, le=50.0)
    drawdown_half_budget_pct: float = Field(default=5.0, gt=0.5, le=20.0)
    min_trades_for_empirical_vol: int = Field(default=10, ge=5, le=100)


class StrategyBudgetSlice(BaseModel):
    strategy_id: str
    target_weight_pct: float
    current_risk_pct: float
    allocated_risk_budget_pct: float
    remaining_risk_budget_pct: float
    empirical_r_vol: float | None = None
    estimation_basis: str  # "shrinkage_inverse_vol" | "equal_weight_prior"
    drift_pct: float
    rebalance_recommended: bool


class AllocationDecisionRecord(BaseModel):
    decision_id: str = Field(default_factory=lambda: f"alloc-{uuid4().hex[:10]}")
    timestamp: datetime = Field(default_factory=utc_now)
    workspace_id: str
    client_order_id: str
    symbol: str
    strategy_id: str
    approved_risk_multiplier: float = Field(ge=0.0, le=1.0)
    portfolio_open_risk_pct: float
    effective_portfolio_budget_pct: float
    drawdown_scale: float
    correlation_scale: float
    strategy_budget_remaining_pct: float
    rationale: str
    inputs: dict[str, Any] = Field(default_factory=dict)


class PortfolioIntelligenceSnapshot(BaseModel):
    generated_at: datetime = Field(default_factory=utc_now)
    equity_usd: float
    gross_notional_exposure_usd: float
    net_notional_exposure_usd: float
    capital_utilization_pct: float
    total_open_risk_pct: float
    effective_portfolio_risk_budget_pct: float
    remaining_portfolio_risk_budget_pct: float
    drawdown_budget_scale: float
    rebalance_required: bool
    strategy_budgets: list[StrategyBudgetSlice] = Field(default_factory=list)
    instrument_risk_contributions_pct: dict[str, float] = Field(default_factory=dict)
    net_currency_concentration_pct: dict[str, float] = Field(default_factory=dict)
    gross_currency_concentration_pct: dict[str, float] = Field(default_factory=dict)
    recent_decisions_count: int = 0


class PortfolioAllocationEngine:
    """Risk-budgeting & capital allocation engine integrated into the execution pipeline."""

    def __init__(self, config: PortfolioAllocationConfig | None = None) -> None:
        self.config = config or PortfolioAllocationConfig()
        self._decisions: deque[AllocationDecisionRecord] = deque(maxlen=500)

    def _drawdown_budget_scale(self, drawdown_pct: float) -> float:
        if drawdown_pct <= 0.0:
            return 1.0
        half_dd = self.config.drawdown_half_budget_pct
        if drawdown_pct >= half_dd * 2.0:
            return 0.25
        if drawdown_pct >= half_dd:
            ratio = (drawdown_pct - half_dd) / max(half_dd, 0.1)
            return round(max(0.25, 0.50 - 0.25 * ratio), 3)
        ratio = drawdown_pct / max(half_dd, 0.1)
        return round(1.0 - 0.50 * ratio, 3)

    def compute_strategy_budgets(
        self,
        *,
        strategy_ids: list[str],
        portfolio: PortfolioManager,
        account: AccountSnapshot,
        closed_trades: list[ClosedTrade] | None = None,
    ) -> tuple[list[StrategyBudgetSlice], float, float]:
        """Compute shrinkage-stabilized inverse-volatility risk budgets across active strategies."""
        active = sorted(set(strategy_ids)) or ["manual"]
        n = len(active)
        eq_weight = 1.0 / n
        dd_scale = self._drawdown_budget_scale(account.drawdown_pct)
        eff_budget = round(self.config.portfolio_risk_budget_pct * dd_scale, 3)

        trades_by_strat: dict[str, list[float]] = {}
        for t in closed_trades or []:
            trades_by_strat.setdefault(t.strategy_id, []).append(float(t.r_multiple))

        raw_inv_vols: dict[str, float] = {}
        empirical_vols: dict[str, float | None] = {}
        bases: dict[str, str] = {}
        for sid in active:
            rs = trades_by_strat.get(sid, [])
            if len(rs) >= self.config.min_trades_for_empirical_vol:
                vol = float(np.std(np.array(rs, dtype=float), ddof=1))
                vol = max(0.25, min(5.0, vol))  # Bounded safeguard against unstable variance estimates
                empirical_vols[sid] = round(vol, 3)
                raw_inv_vols[sid] = 1.0 / vol
                bases[sid] = "shrinkage_inverse_vol"
            else:
                empirical_vols[sid] = None
                raw_inv_vols[sid] = 1.0
                bases[sid] = "equal_weight_prior"

        inv_sum = sum(raw_inv_vols.values()) or 1.0
        lam = self.config.shrinkage_to_equal_weight
        cap_w = self.config.max_strategy_risk_share_pct / 100.0

        weights: dict[str, float] = {}
        for sid in active:
            emp_w = raw_inv_vols[sid] / inv_sum
            shrunk = (1.0 - lam) * emp_w + lam * eq_weight
            weights[sid] = min(cap_w, shrunk) if n > 1 else 1.0
        w_sum = sum(weights.values()) or 1.0
        weights = {sid: w / w_sum for sid, w in weights.items()}

        cur_risk_by_strat = portfolio.risk_contribution_by_strategy_pct(account.equity_usd)
        total_open = portfolio.total_open_risk_pct(account.equity_usd)
        slices: list[StrategyBudgetSlice] = []
        for sid in active:
            w_pct = round(weights[sid] * 100.0, 2)
            alloc_risk = round(eff_budget * weights[sid], 3)
            cur_r = cur_risk_by_strat.get(sid, 0.0)
            rem_r = round(max(0.0, alloc_risk - cur_r), 3)
            cur_share = (cur_r / total_open) * 100.0 if total_open > 0 else 0.0
            drift = round(cur_share - w_pct, 2) if total_open > 0 else 0.0
            slices.append(
                StrategyBudgetSlice(
                    strategy_id=sid,
                    target_weight_pct=w_pct,
                    current_risk_pct=cur_r,
                    allocated_risk_budget_pct=alloc_risk,
                    remaining_risk_budget_pct=rem_r,
                    empirical_r_vol=empirical_vols[sid],
                    estimation_basis=bases[sid],
                    drift_pct=drift,
                    rebalance_recommended=abs(drift) >= self.config.rebalance_drift_threshold_pct,
                )
            )
        return slices, eff_budget, dd_scale

    def snapshot(
        self,
        *,
        strategy_ids: list[str],
        portfolio: PortfolioManager,
        account: AccountSnapshot,
        closed_trades: list[ClosedTrade] | None = None,
    ) -> PortfolioIntelligenceSnapshot:
        slices, eff_budget, dd_scale = self.compute_strategy_budgets(
            strategy_ids=strategy_ids,
            portfolio=portfolio,
            account=account,
            closed_trades=closed_trades,
        )
        open_risk = portfolio.total_open_risk_pct(account.equity_usd)
        return PortfolioIntelligenceSnapshot(
            equity_usd=round(account.equity_usd, 2),
            gross_notional_exposure_usd=portfolio.gross_notional_exposure_usd(),
            net_notional_exposure_usd=portfolio.net_notional_exposure_usd(),
            capital_utilization_pct=portfolio.capital_utilization_pct(account),
            total_open_risk_pct=open_risk,
            effective_portfolio_risk_budget_pct=eff_budget,
            remaining_portfolio_risk_budget_pct=round(max(0.0, eff_budget - open_risk), 3),
            drawdown_budget_scale=dd_scale,
            rebalance_required=any(s.rebalance_recommended for s in slices),
            strategy_budgets=slices,
            instrument_risk_contributions_pct=portfolio.risk_contribution_by_instrument_pct(
                account.equity_usd
            ),
            net_currency_concentration_pct=portfolio.currency_concentration_pct(account),
            gross_currency_concentration_pct=portfolio.gross_currency_concentration_pct(account),
            recent_decisions_count=len(self._decisions),
        )

    def evaluate_order_allocation(
        self,
        *,
        order: OrderRequest,
        portfolio: PortfolioManager,
        account: AccountSnapshot,
        correlation_scaling_factor: float = 1.0,
        per_trade_risk_pct: float = 1.0,
    ) -> AllocationDecisionRecord:
        """Determine risk-budget multiplier for an incoming order & record an auditable decision."""
        dd_scale = self._drawdown_budget_scale(account.drawdown_pct)
        eff_budget = round(self.config.portfolio_risk_budget_pct * dd_scale, 3)
        open_risk = portfolio.total_open_risk_pct(account.equity_usd)
        remaining_port = max(0.0, eff_budget - open_risk)

        strat_risk = portfolio.risk_contribution_by_strategy_pct(account.equity_usd).get(
            order.strategy_id, 0.0
        )
        strat_cap = eff_budget * (self.config.max_strategy_risk_share_pct / 100.0)
        rem_strat = max(0.0, strat_cap - strat_risk)

        corr_scale = max(0.25, min(1.0, float(correlation_scaling_factor)))
        if not self.config.enabled:
            mult = 1.0
            rationale = "Portfolio allocator disabled; delegating full risk sizing to RiskEngine."
        elif remaining_port <= 0.01:
            mult = 0.0
            rationale = (
                f"Portfolio risk budget exhausted (open risk {open_risk:.2f}% >= "
                f"effective budget {eff_budget:.2f}%)."
            )
        else:
            budget_ratio = min(1.0, remaining_port / max(per_trade_risk_pct, 0.05))
            # Only apply strategy concentration cap when at least 1 other position is open
            if portfolio.get_positions() and rem_strat < per_trade_risk_pct:
                strat_ratio = max(0.0, rem_strat / max(per_trade_risk_pct, 0.05))
            else:
                strat_ratio = 1.0
            mult = round(max(0.0, min(1.0, min(budget_ratio, strat_ratio) * corr_scale)), 3)
            reasons = [
                f"open_risk={open_risk:.2f}%/{eff_budget:.2f}%",
                f"dd_scale={dd_scale:.2f}x",
                f"corr_scale={corr_scale:.2f}x",
            ]
            if strat_ratio < 1.0:
                reasons.append(f"strategy_cap_scale={strat_ratio:.2f}x")
            rationale = f"Portfolio risk-budget multiplier {mult:.2f}x ({', '.join(reasons)})."

        rec = AllocationDecisionRecord(
            workspace_id=order.workspace_id,
            client_order_id=order.client_order_id,
            symbol=order.symbol,
            strategy_id=order.strategy_id,
            approved_risk_multiplier=mult,
            portfolio_open_risk_pct=open_risk,
            effective_portfolio_budget_pct=eff_budget,
            drawdown_scale=dd_scale,
            correlation_scale=corr_scale,
            strategy_budget_remaining_pct=round(rem_strat, 3),
            rationale=rationale,
            inputs={
                "drawdown_pct": round(account.drawdown_pct, 2),
                "equity_usd": round(account.equity_usd, 2),
                "open_positions": len(portfolio.get_positions()),
                "requested_risk_pct": per_trade_risk_pct,
            },
        )
        self._decisions.append(rec)
        return rec

    def recent_decisions(self, limit: int = 50) -> list[dict[str, Any]]:
        return [d.model_dump(mode="json") for d in list(reversed(self._decisions))[:limit]]
