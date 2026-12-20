"""Position and account reconciliation between internal CYRVANTA ledger and broker state."""

from __future__ import annotations

from shared.models.trading import (
    AccountSnapshot,
    Position,
    ReconciliationDiscrepancy,
    ReconciliationReport,
)


class PositionReconciler:
    """Compares internal open positions and account invariants against broker-reported state."""

    def reconcile(
        self,
        internal_positions: list[Position],
        broker_positions: list[Position],
        *,
        broker_account: AccountSnapshot | None = None,
    ) -> ReconciliationReport:
        internal_map = {p.position_id: p for p in internal_positions}
        broker_map = {p.position_id: p for p in broker_positions}

        discrepancies: list[ReconciliationDiscrepancy] = []
        account_discrepancies: list[str] = []
        matched = 0

        for pid, ipos in internal_map.items():
            if pid not in broker_map:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        discrepancy_type="missing_at_broker",
                        symbol=ipos.symbol,
                        position_id=pid,
                        internal_value=ipos.volume_lots,
                        broker_value=None,
                        details=f"Position {pid} exists internally but is absent at broker.",
                    )
                )
                continue
            bpos = broker_map[pid]
            if ipos.side != bpos.side:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        discrepancy_type="side_mismatch",
                        symbol=ipos.symbol,
                        position_id=pid,
                        internal_value=ipos.side.value,
                        broker_value=bpos.side.value,
                        details=f"Position {pid} side mismatch: internal={ipos.side}, broker={bpos.side}.",
                    )
                )
            elif abs(ipos.volume_lots - bpos.volume_lots) > 1e-6:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        discrepancy_type="volume_mismatch",
                        symbol=ipos.symbol,
                        position_id=pid,
                        internal_value=ipos.volume_lots,
                        broker_value=bpos.volume_lots,
                        details=(
                            f"Position {pid} volume mismatch: "
                            f"internal={ipos.volume_lots}, broker={bpos.volume_lots}."
                        ),
                    )
                )
            elif (
                ipos.stop_loss is not None
                and bpos.stop_loss is not None
                and abs(ipos.stop_loss - bpos.stop_loss) > 1e-4
            ):
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        discrepancy_type="stop_loss_mismatch",
                        symbol=ipos.symbol,
                        position_id=pid,
                        internal_value=ipos.stop_loss,
                        broker_value=bpos.stop_loss,
                        details=(
                            f"Position {pid} stop-loss mismatch: "
                            f"internal={ipos.stop_loss}, broker={bpos.stop_loss}."
                        ),
                    )
                )
            else:
                matched += 1

        for pid, bpos in broker_map.items():
            if pid not in internal_map:
                discrepancies.append(
                    ReconciliationDiscrepancy(
                        discrepancy_type="orphan_at_broker",
                        symbol=bpos.symbol,
                        position_id=pid,
                        internal_value=None,
                        broker_value=bpos.volume_lots,
                        details=f"Unregistered orphan position {pid} found open at broker.",
                    )
                )

        if broker_account is not None:
            if broker_account.equity_usd < 0.0:
                account_discrepancies.append(
                    f"Negative broker account equity reported (${broker_account.equity_usd:.2f})."
                )
            if (
                broker_account.margin_used_usd > 0
                and broker_account.equity_usd > 0
                and broker_account.free_margin_usd < -0.01
            ):
                account_discrepancies.append(
                    f"Margin deficit detected: free_margin_usd=${broker_account.free_margin_usd:.2f}."
                )

        return ReconciliationReport(
            matched_count=matched,
            internal_count=len(internal_positions),
            broker_count=len(broker_positions),
            discrepancies=discrepancies,
            account_discrepancies=account_discrepancies,
        )
