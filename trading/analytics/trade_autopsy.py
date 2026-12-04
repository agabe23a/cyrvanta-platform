"""RIVAL INNOVATION #3A: Trade Autopsy — Behavioral Edge Forensics & Rule Adherence Attribution.

Analyzes actual closed demo trades by execution source (Radar A+ Confirmed vs Strategy Engine
vs Manual Override), trading session (Asia / London / New York / Overlap), and asset class to
reveal strictly factual edge vs leakage attribution — never inventing fake statistics.
"""

from __future__ import annotations

from collections import defaultdict

from pydantic import BaseModel, Field

from shared.models.trading import ClosedTrade
from trading.intelligence.radar import INSTITUTIONAL_STRATEGY_NAMES


class AutopsyBucket(BaseModel):
    label: str
    trades: int
    win_rate_pct: float
    avg_r_multiple: float
    net_pnl_usd: float
    verdict: str  # "EDGE_DRIVER" | "NEUTRAL" | "EDGE_LEAK"


class TradeAutopsyReport(BaseModel):
    total_trades_analyzed: int
    overall_avg_r: float
    overall_net_pnl_usd: float
    rule_adherence_score: float = Field(ge=0.0, le=100.0)
    top_edge_driver: str
    top_leak_warning: str
    by_session: list[AutopsyBucket] = Field(default_factory=list)
    by_strategy: list[AutopsyBucket] = Field(default_factory=list)
    by_symbol: list[AutopsyBucket] = Field(default_factory=list)
    actionable_findings: list[str] = Field(default_factory=list)


def _classify_session(hour_utc: int) -> str:
    if 12 <= hour_utc < 16:
        return "London–NY Overlap"
    if 7 <= hour_utc < 12:
        return "London Session"
    if 16 <= hour_utc < 21:
        return "New York Afternoon"
    return "Asia / Off-Peak"


def _build_buckets(grouped: dict[str, list[ClosedTrade]]) -> list[AutopsyBucket]:
    rows: list[AutopsyBucket] = []
    for label, items in grouped.items():
        n = len(items)
        wins = sum(1 for t in items if t.net_pnl_usd > 0)
        wr = round((wins / n) * 100.0, 1) if n else 0.0
        avg_r = round(sum(t.r_multiple for t in items) / n, 3) if n else 0.0
        net = round(sum(t.net_pnl_usd for t in items), 2)
        verdict = "EDGE_DRIVER" if avg_r >= 0.25 else ("EDGE_LEAK" if avg_r <= -0.15 else "NEUTRAL")
        rows.append(
            AutopsyBucket(
                label=label,
                trades=n,
                win_rate_pct=wr,
                avg_r_multiple=avg_r,
                net_pnl_usd=net,
                verdict=verdict,
            )
        )
    rows.sort(key=lambda r: (r.avg_r_multiple, r.net_pnl_usd), reverse=True)
    return rows


class TradeAutopsyEngine:
    """Produces factual post-trade behavioral forensics strictly from realized ClosedTrade history."""

    def analyze(self, closed_trades: list[ClosedTrade]) -> TradeAutopsyReport:
        if not closed_trades:
            return TradeAutopsyReport(
                total_trades_analyzed=0,
                overall_avg_r=0.0,
                overall_net_pnl_usd=0.0,
                rule_adherence_score=100.0,
                top_edge_driver="Awaiting closed demo trades",
                top_leak_warning="No leakage detected yet — close demo trades to generate forensics.",
                actionable_findings=[
                    "CYRVANTA strictly refuses to fabricate autopsy statistics from zero trades.",
                    (
                        "Place and close demo orders via Radar One-Click or Trade Desk "
                        "to populate session & engine forensics."
                    ),
                ],
            )

        by_session_map: dict[str, list[ClosedTrade]] = defaultdict(list)
        by_strat_map: dict[str, list[ClosedTrade]] = defaultdict(list)
        by_sym_map: dict[str, list[ClosedTrade]] = defaultdict(list)

        adherent_count = 0
        for tr in closed_trades:
            by_session_map[_classify_session(tr.opened_at.hour)].append(tr)
            pretty_strat = INSTITUTIONAL_STRATEGY_NAMES.get(
                tr.strategy_id,
                "Manual Desk Order"
                if "manual" in tr.strategy_id.lower()
                else tr.strategy_id.replace("_", " ").title(),
            )
            by_strat_map[pretty_strat].append(tr)
            by_sym_map[tr.symbol].append(tr)
            if tr.stop_loss is not None and tr.take_profit is not None and tr.r_multiple >= -1.15:
                adherent_count += 1

        by_session = _build_buckets(by_session_map)
        by_strat = _build_buckets(by_strat_map)
        by_sym = _build_buckets(by_sym_map)

        overall_avg_r = round(sum(t.r_multiple for t in closed_trades) / len(closed_trades), 3)
        overall_net = round(sum(t.net_pnl_usd for t in closed_trades), 2)
        adherence = round((adherent_count / len(closed_trades)) * 100.0, 1)

        top_edge = (
            f"{by_strat[0].label} ({by_strat[0].avg_r_multiple:+.2f}R avg across {by_strat[0].trades} trades)"
            if by_strat
            else "Insufficient sample"
        )
        worst_buckets = [b for b in (by_strat + by_session) if b.verdict == "EDGE_LEAK"]
        if worst_buckets:
            worst = min(worst_buckets, key=lambda b: b.avg_r_multiple)
            top_leak = f"{worst.label} ({worst.avg_r_multiple:+.2f}R avg · ${worst.net_pnl_usd:+.2f})"
        else:
            top_leak = "No statistically negative leakage bucket detected."

        findings: list[str] = []
        if by_session:
            best_s = by_session[0]
            findings.append(
                f"Strongest window: {best_s.label} "
                f"({best_s.win_rate_pct:.1f}% win rate, {best_s.avg_r_multiple:+.2f}R)."
            )
        if by_strat and len(by_strat) > 1 and by_strat[-1].avg_r_multiple < 0:
            findings.append(
                f"Consider tightening confluence threshold or disabling {by_strat[-1].label} "
                f"({by_strat[-1].avg_r_multiple:+.2f}R realized)."
            )
        if adherence < 90.0:
            findings.append(
                f"Stop-loss discipline score is {adherence:.1f}% — avoid widening stops past -1.0R."
            )
        else:
            findings.append(
                f"Institutional risk discipline score: {adherence:.1f}% adherence to hard SL/TP bounds."
            )

        return TradeAutopsyReport(
            total_trades_analyzed=len(closed_trades),
            overall_avg_r=overall_avg_r,
            overall_net_pnl_usd=overall_net,
            rule_adherence_score=adherence,
            top_edge_driver=top_edge,
            top_leak_warning=top_leak,
            by_session=by_session,
            by_strategy=by_strat,
            by_symbol=by_sym[:10],
            actionable_findings=findings,
        )
