"""Per-workspace isolated trading runtime container (broker, risk, execution, strategies, analytics)."""

from __future__ import annotations

from dataclasses import dataclass

from backend.config import Settings
from backend.database.models import RiskConfigModel, WorkspaceModel
from shared.constants.markets import AutonomyMode
from trading.analytics.metrics import AnalyticsEngine
from trading.brokers.base import BrokerAdapter
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.execution.audit import TradeAuditLedger
from trading.execution.engine import ExecutionEngine
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry


@dataclass
class WorkspaceRuntime:
    workspace_id: str
    broker: BrokerAdapter
    portfolio: PortfolioManager
    risk_engine: RiskEngine
    execution_engine: ExecutionEngine
    strategy_registry: StrategyRegistry
    strategy_coordinator: StrategyCoordinator
    intelligence: MarketIntelligenceEngine
    analytics: AnalyticsEngine


class TradingRuntimeManager:
    """Manages tenant-isolated trading runtimes keyed by workspace_id."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._runtimes: dict[str, WorkspaceRuntime] = {}

    def _create_broker(self) -> BrokerAdapter:
        if self._settings.broker_adapter == "mt5_bridge":
            return MT5BridgeClient(
                base_url=self._settings.mt5_bridge_url,
                api_key=self._settings.mt5_bridge_api_key,
                timeout_seconds=self._settings.mt5_bridge_timeout_seconds,
                demo_only_enforced=self._settings.mt5_demo_only_enforced,
            )
        return SimulatedDemoBrokerAdapter()

    def get_or_create(
        self,
        workspace: WorkspaceModel,
        risk_config: RiskConfigModel | None = None,
    ) -> WorkspaceRuntime:
        if workspace.id in self._runtimes:
            return self._runtimes[workspace.id]

        limits = (
            RiskLimits(
                max_per_trade_pct=risk_config.max_per_trade_pct,
                max_daily_loss_pct=risk_config.max_daily_loss_pct,
                max_drawdown_pct=risk_config.max_drawdown_pct,
                max_exposure_pct=risk_config.max_exposure_pct,
                max_single_instrument_exposure_pct=risk_config.max_single_instrument_exposure_pct,
                max_open_positions=risk_config.max_open_positions,
                max_position_lots=risk_config.max_position_lots,
                min_risk_reward=risk_config.min_risk_reward,
                max_spread_pips=risk_config.max_spread_pips,
                max_data_age_seconds=risk_config.max_data_age_seconds,
                allow_live_trading=self._settings.allow_live_trading,
            )
            if risk_config is not None
            else RiskLimits(
                max_per_trade_pct=self._settings.risk_max_per_trade_pct,
                max_daily_loss_pct=self._settings.risk_max_daily_loss_pct,
                max_drawdown_pct=self._settings.risk_max_drawdown_pct,
                max_exposure_pct=self._settings.risk_max_exposure_pct,
                max_single_instrument_exposure_pct=self._settings.risk_max_single_instrument_exposure_pct,
                max_open_positions=self._settings.risk_max_open_positions,
                max_position_lots=self._settings.risk_max_position_lots,
                min_risk_reward=self._settings.risk_min_risk_reward,
                max_spread_pips=self._settings.risk_max_spread_pips,
                max_data_age_seconds=self._settings.risk_max_data_age_seconds,
                allow_live_trading=self._settings.allow_live_trading,
            )
        )

        kill_switch = KillSwitchState(
            emergency_stop_active=bool(risk_config.emergency_stop_active) if risk_config else False,
            emergency_stop_reason=risk_config.emergency_stop_reason if risk_config else None,
            new_trades_disabled=bool(risk_config.new_trades_disabled) if risk_config else False,
            autonomy_mode=AutonomyMode(workspace.autonomy_mode),
        )

        broker = self._create_broker()
        portfolio = PortfolioManager(leverage=limits.leverage)
        risk_engine = RiskEngine(limits=limits, kill_switch=kill_switch)
        audit_ledger = TradeAuditLedger()
        execution_engine = ExecutionEngine(
            broker=broker,
            risk_engine=risk_engine,
            portfolio=portfolio,
            audit_ledger=audit_ledger,
        )
        registry = StrategyRegistry()
        coordinator = StrategyCoordinator(registry)
        intelligence = MarketIntelligenceEngine()
        analytics = AnalyticsEngine()

        runtime = WorkspaceRuntime(
            workspace_id=workspace.id,
            broker=broker,
            portfolio=portfolio,
            risk_engine=risk_engine,
            execution_engine=execution_engine,
            strategy_registry=registry,
            strategy_coordinator=coordinator,
            intelligence=intelligence,
            analytics=analytics,
        )
        self._runtimes[workspace.id] = runtime
        return runtime
