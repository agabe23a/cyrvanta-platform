"""2-Week Auditable Live/Paper Trading Evaluation & Decision Adjustment Engine."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from shared.models.trading import ClosedTrade, TradeAuditRecord
from shared.utilities.time_utils import ensure_utc, utc_now
from trading.analytics.metrics import AnalyticsEngine


class DailyAuditPoint(BaseModel):
    date_utc: str
    trades: int
    wins: int
    losses: int
    net_pnl_usd: float
    cumulative_pnl_usd: float


class BucketAttribution(BaseModel):
    key: str
    trades: int
    wins: int
    win_rate_pct: float
    net_pnl_usd: float
    expectancy_usd: float
    avg_slippage_pips: float


class AdjustmentRecommendation(BaseModel):
    priority: str  # HIGH | MEDIUM | INFO
    category: str  # RISK | EXECUTION | STRATEGY | SESSION | DATA
    title: str
    evidence: str
    suggested_action: str


class TwoWeekAuditReport(BaseModel):
    workspace_id: str
    environment_filter: str
    window_days: int
    window_start_utc: datetime
    window_end_utc: datetime
    generated_at_utc: datetime
    sample_sufficient: bool
    summary: dict[str, Any]
    daily_curve: list[DailyAuditPoint] = Field(default_factory=list)
    by_strategy: list[BucketAttribution] = Field(default_factory=list)
    by_symbol: list[BucketAttribution] = Field(default_factory=list)
    by_session: list[BucketAttribution] = Field(default_factory=list)
    execution_quality: dict[str, Any] = Field(default_factory=dict)
    risk_rejections: list[dict[str, Any]] = Field(default_factory=list)
    recommendations: list[AdjustmentRecommendation] = Field(default_factory=list)

    def to_markdown(self) -> str:
        s_trades = self.summary.get("total_trades", 0)
        s_wr = self.summary.get("win_rate_pct", 0)
        s_net = self.summary.get("net_pnl_usd", 0)
        s_dd = self.summary.get("max_drawdown_pct", 0)
        s_pf = self.summary.get("profit_factor", 0)
        lines = [
            f"# CYRVANTA {self.window_days}-Day Auditable Trading Review ({self.environment_filter.upper()})",
            f"- **Window**: `{self.window_start_utc.isoformat()}` -> `{self.window_end_utc.isoformat()}`",
            f"- **Sample Sufficient (>=15 trades)**: `{self.sample_sufficient}`",
            (
                f"- **Trades**: {s_trades} | **Win Rate**: {s_wr:.2f}% | **Net PnL**: ${s_net:+.2f} | "
                f"**Max DD**: {s_dd:.2f}% | **Profit Factor**: {s_pf:.2f}"
            ),
            "",
            "## Strategy Attribution",
        ]
        for b in self.by_strategy:
            lines.append(
                f"- `{b.key}`: {b.trades} trades, WR {b.win_rate_pct:.1f}%, "
                f"Exp ${b.expectancy_usd:+.2f}, Net ${b.net_pnl_usd:+.2f}, Slip {b.avg_slippage_pips:+.2f}p"
            )
        lines.append("")
        lines.append("## Session Attribution (UTC)")
        for b in self.by_session:
            lines.append(
                f"- **{b.key}**: {b.trades} trades, WR {b.win_rate_pct:.1f}%, Net ${b.net_pnl_usd:+.2f}"
            )
        lines.append("")
        lines.append("## Actionable Adjustment Decisions")
        for rec in self.recommendations:
            lines.append(f"- **[{rec.priority} · {rec.category}] {rec.title}**")
            lines.append(f"  - Evidence: {rec.evidence}")
            lines.append(f"  - Adjustment: {rec.suggested_action}")
        return "\n".join(lines)


def _utc_session(ts: datetime) -> str:
    h = ensure_utc(ts).hour
    if 0 <= h < 7:
        return "Asian (00-07 UTC)"
    if 7 <= h < 12:
        return "London Open (07-12 UTC)"
    if 12 <= h < 16:
        return "London/NY Overlap (12-16 UTC)"
    if 16 <= h < 21:
        return "NY Afternoon (16-21 UTC)"
    return "Rollover (21-00 UTC)"


class TwoWeekEvaluationEngine:
    """Builds an auditable 14-day (or N-day) evaluation dossier & concrete parameter adjustments."""

    def __init__(self) -> None:
        self._analytics = AnalyticsEngine()

    def _bucketize(self, groups: dict[str, list[ClosedTrade]]) -> list[BucketAttribution]:
        rows: list[BucketAttribution] = []
        for k, items in groups.items():
            n = len(items)
            wins = sum(1 for t in items if t.net_pnl_usd > 0)
            net = sum(t.net_pnl_usd for t in items)
            slip = sum(t.slippage_pips for t in items) / max(1, n)
            rows.append(
                BucketAttribution(
                    key=k,
                    trades=n,
                    wins=wins,
                    win_rate_pct=round((wins / n) * 100.0, 2) if n else 0.0,
                    net_pnl_usd=round(net, 2),
                    expectancy_usd=round(net / n, 2) if n else 0.0,
                    avg_slippage_pips=round(slip, 3),
                )
            )
        rows.sort(key=lambda r: r.net_pnl_usd, reverse=True)
        return rows

    def evaluate(
        self,
        *,
        workspace_id: str,
        closed_trades: list[ClosedTrade],
        audit_records: list[TradeAuditRecord],
        initial_capital_usd: float,
        window_days: int = 14,
        environment_filter: str = "all",
        now: datetime | None = None,
    ) -> TwoWeekAuditReport:
        end_dt = ensure_utc(now) if now is not None else utc_now()
        start_dt = end_dt - timedelta(days=max(1, min(90, window_days)))

        env_norm = environment_filter.strip().lower()
        filtered_trades = [
            t
            for t in closed_trades
            if ensure_utc(t.closed_at) >= start_dt
            and ensure_utc(t.closed_at) <= end_dt
            and (env_norm == "all" or t.environment.lower() == env_norm)
        ]
        filtered_trades.sort(key=lambda t: ensure_utc(t.closed_at))

        summary = self._analytics.compute_summary(
            filtered_trades,
            initial_capital_usd=max(10.0, initial_capital_usd),
        )

        # Daily equity & PnL curve
        daily_groups: dict[str, list[ClosedTrade]] = defaultdict(list)
        by_strat: dict[str, list[ClosedTrade]] = defaultdict(list)
        by_sym: dict[str, list[ClosedTrade]] = defaultdict(list)
        by_sess: dict[str, list[ClosedTrade]] = defaultdict(list)

        for t in filtered_trades:
            day_k = ensure_utc(t.closed_at).strftime("%Y-%m-%d")
            daily_groups[day_k].append(t)
            by_strat[t.strategy_id].append(t)
            by_sym[t.symbol].append(t)
            by_sess[_utc_session(t.opened_at)].append(t)

        daily_curve: list[DailyAuditPoint] = []
        cum = 0.0
        for day_k in sorted(daily_groups.keys()):
            items = daily_groups[day_k]
            day_net = round(sum(t.net_pnl_usd for t in items), 2)
            cum = round(cum + day_net, 2)
            wins = sum(1 for t in items if t.net_pnl_usd > 0)
            daily_curve.append(
                DailyAuditPoint(
                    date_utc=day_k,
                    trades=len(items),
                    wins=wins,
                    losses=len(items) - wins,
                    net_pnl_usd=day_net,
                    cumulative_pnl_usd=cum,
                )
            )

        strat_rows = self._bucketize(by_strat)
        sym_rows = self._bucketize(by_sym)
        sess_rows = self._bucketize(by_sess)

        # Execution quality & cost leakage
        total_trades = len(filtered_trades)
        avg_slip = (
            round(sum(abs(t.slippage_pips) for t in filtered_trades) / total_trades, 3)
            if total_trades
            else 0.0
        )
        total_costs = round(
            sum(t.spread_cost_usd + t.commission_usd + t.slippage_cost_usd for t in filtered_trades),
            2,
        )
        gross_pnl = round(sum(t.gross_pnl_usd for t in filtered_trades), 2)
        exec_quality = {
            "total_trades": total_trades,
            "avg_abs_slippage_pips": avg_slip,
            "total_execution_costs_usd": total_costs,
            "gross_pnl_usd": gross_pnl,
            "net_pnl_usd": summary.net_pnl_usd,
            "cost_to_gross_pct": round((total_costs / abs(gross_pnl)) * 100.0, 2)
            if abs(gross_pnl) > 1e-6
            else 0.0,
        }

        # Risk rejection telemetry inside evaluation window
        rej_counter: Counter[str] = Counter()
        for rec in audit_records:
            if ensure_utc(rec.created_at) < start_dt or ensure_utc(rec.created_at) > end_dt:
                continue
            if not rec.accepted:
                reason = rec.decision_reasons[0] if rec.decision_reasons else "Unspecified Risk Gate Block"
                rej_counter[reason.split(":")[0].strip()[:80]] += 1
        risk_rejections = [{"reason": r, "count": c} for r, c in rej_counter.most_common(8)]

        # Concrete Adjustment Decisions
        recs: list[AdjustmentRecommendation] = []
        sample_sufficient = total_trades >= 15

        if total_trades == 0:
            recs.append(
                AdjustmentRecommendation(
                    priority="INFO",
                    category="DATA",
                    title="Evaluation window started — awaiting closed trades",
                    evidence=f"0 closed trades found in the last {window_days} day(s) ({env_norm}).",
                    suggested_action=(
                        "Keep Automation Bot (or Assisted mode) active for 14 days, then re-run this audit "
                        "before modifying risk limits or increasing lot sizes."
                    ),
                )
            )
        else:
            if not sample_sufficient:
                recs.append(
                    AdjustmentRecommendation(
                        priority="INFO",
                        category="DATA",
                        title=f"Low statistical sample ({total_trades}/15 minimum trades)",
                        evidence=f"Observed only {total_trades} closed trades in {window_days} days.",
                        suggested_action=(
                            "Avoid major strategy deletions until at least 15–30 trades accumulate."
                        ),
                    )
                )
            if summary.max_drawdown_pct >= 5.0:
                recs.append(
                    AdjustmentRecommendation(
                        priority="HIGH",
                        category="RISK",
                        title=f"Drawdown reached {summary.max_drawdown_pct:.2f}% during 2-week audit",
                        evidence=(
                            f"Max drawdown {summary.max_drawdown_pct:.2f}% "
                            f"(Net ${summary.net_pnl_usd:+.2f})."
                        ),
                        suggested_action=(
                            "Reduce `max_per_trade_pct` (e.g. 1.0% -> 0.5%) and verify "
                            "Drawdown Throttle trigger <= 2.0%."
                        ),
                    )
                )
            for sr in strat_rows:
                if sr.trades >= 4 and sr.net_pnl_usd < 0 and sr.win_rate_pct < 42.0:
                    recs.append(
                        AdjustmentRecommendation(
                            priority="HIGH",
                            category="STRATEGY",
                            title=f"Underperforming strategy `{sr.key}`",
                            evidence=(
                                f"{sr.trades} trades, WR {sr.win_rate_pct:.1f}%, "
                                f"Expectancy ${sr.expectancy_usd:+.2f}/trade."
                            ),
                            suggested_action=(
                                f"Disable or bench `{sr.key}` in Bot Config / Adaptive Learner and "
                                "raise `min_signal_quality` to 75%+."
                            ),
                        )
                    )
            for ss in sess_rows:
                if ss.trades >= 4 and ss.net_pnl_usd < 0:
                    sess_label = ss.key.split("(")[0].strip()
                    recs.append(
                        AdjustmentRecommendation(
                            priority="MEDIUM",
                            category="SESSION",
                            title=f"Negative edge in `{ss.key}`",
                            evidence=(
                                f"{ss.trades} trades, Net ${ss.net_pnl_usd:+.2f}, "
                                f"WR {ss.win_rate_pct:.1f}%."
                            ),
                            suggested_action=(
                                f"Remove `{sess_label}` from `allowed_sessions` so scalpers "
                                "trade high-liquidity London/NY hours only."
                            ),
                        )
                    )
            if avg_slip > 1.2:
                recs.append(
                    AdjustmentRecommendation(
                        priority="HIGH",
                        category="EXECUTION",
                        title=f"Elevated average slippage ({avg_slip:.2f} pips)",
                        evidence=(
                            f"Average absolute slippage across {total_trades} trades "
                            f"is {avg_slip:.2f}p."
                        ),
                        suggested_action=(
                            "Tighten `max_slippage_pips` on your Broker profile, enable Economic "
                            "Blackout 15m before/after red news, and compare venues in Broker X-Ray."
                        ),
                    )
                )
            for sy in sym_rows:
                if sy.trades >= 4 and sy.net_pnl_usd < 0 and sy.win_rate_pct < 40.0:
                    recs.append(
                        AdjustmentRecommendation(
                            priority="MEDIUM",
                            category="EXECUTION",
                            title=f"Consistent loss drag on {sy.key}",
                            evidence=f"{sy.trades} trades on {sy.key} yielded ${sy.net_pnl_usd:+.2f}.",
                            suggested_action=(
                                f"Exclude {sy.key} from active scalping watchlist or "
                                "tighten `max_spread_pips`."
                            ),
                        )
                    )
            if not recs:
                recs.append(
                    AdjustmentRecommendation(
                        priority="INFO",
                        category="STRATEGY",
                        title="Healthy 2-week execution profile",
                        evidence=(
                            f"WR {summary.win_rate_pct:.1f}%, PF {summary.profit_factor:.2f}, "
                            f"MaxDD {summary.max_drawdown_pct:.2f}%, Slip {avg_slip:.2f}p."
                        ),
                        suggested_action=(
                            "Maintain current risk parameters; review again after the next 14-day cycle."
                        ),
                    )
                )

        return TwoWeekAuditReport(
            workspace_id=workspace_id,
            environment_filter=env_norm,
            window_days=window_days,
            window_start_utc=start_dt,
            window_end_utc=end_dt,
            generated_at_utc=end_dt,
            sample_sufficient=sample_sufficient,
            summary=summary.model_dump(mode="json"),
            daily_curve=daily_curve,
            by_strategy=strat_rows,
            by_symbol=sym_rows,
            by_session=sess_rows,
            execution_quality=exec_quality,
            risk_rejections=risk_rejections,
            recommendations=recs,
        )
