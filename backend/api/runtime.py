"""Per-workspace isolated trading runtime container (broker, risk, execution, radar, macro, AI analyst)."""

from __future__ import annotations

from dataclasses import dataclass

from backend.config import Settings
from backend.database.models import RiskConfigModel, WorkspaceModel
from shared.constants.markets import ALL_CANONICAL_FOREX_PAIRS, AutonomyMode
from trading.analytics.journal import TradingIntelligenceJournal
from trading.analytics.metrics import AnalyticsEngine
from trading.brokers.base import BrokerAdapter
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.providers import (
    DemoReferenceCalendarProvider,
    EconomicCalendarProvider,
    FMPCalendarAdapter,
    TradingEconomicsAdapter,
)
from trading.economic_calendar.service import EconomicCalendarService
from trading.execution.audit import TradeAuditLedger
from trading.execution.bot_runner import AutomationBotOrchestrator
from trading.execution.engine import ExecutionEngine
from trading.execution.position_manager import LivePositionManager
from trading.intelligence.ai_analyst import AIMarketAnalyst
from trading.intelligence.radar import CyrvantaRadar
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.alerts import PriceAlertEngine
from trading.market_data.symbol_mapper import BrokerSymbolMapper
from trading.news_intelligence.service import NewsIntelligenceService
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry


@dataclass
class WorkspaceRuntime:
    workspace_id: str
    broker: BrokerAdapter
    symbol_mapper: BrokerSymbolMapper
    portfolio: PortfolioManager
    risk_engine: RiskEngine
    execution_engine: ExecutionEngine
    position_manager: LivePositionManager
    bot_orchestrator: AutomationBotOrchestrator
    alert_engine: PriceAlertEngine
    strategy_registry: StrategyRegistry
    strategy_coordinator: StrategyCoordinator
    intelligence: MarketIntelligenceEngine
    radar: CyrvantaRadar
    calendar_service: EconomicCalendarService
    news_service: NewsIntelligenceService
    ai_analyst: AIMarketAnalyst
    analytics: AnalyticsEngine
    journal: TradingIntelligenceJournal
    active_broker_connection_id: str | None = None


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

    def _create_calendar_provider(self) -> EconomicCalendarProvider:
        if (
            self._settings.calendar_provider == "trading_economics"
            and self._settings.trading_economics_api_key
        ):
            return TradingEconomicsAdapter(api_key=self._settings.trading_economics_api_key)
        if self._settings.calendar_provider == "fmp" and self._settings.fmp_api_key:
            return FMPCalendarAdapter(api_key=self._settings.fmp_api_key)
        return DemoReferenceCalendarProvider()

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
        if isinstance(broker, SimulatedDemoBrokerAdapter):
            symbol_mapper = broker.symbol_mapper
        else:
            symbol_mapper = BrokerSymbolMapper(available_symbols=list(ALL_CANONICAL_FOREX_PAIRS))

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
        radar = CyrvantaRadar(
            broker=broker,
            symbol_mapper=symbol_mapper,
            coordinator=coordinator,
            intelligence=intelligence,
        )
        calendar_service = EconomicCalendarService(
            provider=self._create_calendar_provider(),
            pre_event_blackout_minutes=limits.economic_pre_event_minutes,
            post_event_blackout_minutes=limits.economic_post_event_minutes,
        )
        news_service = NewsIntelligenceService()
        ai_analyst = AIMarketAnalyst()
        analytics = AnalyticsEngine()
        journal = TradingIntelligenceJournal()
        position_manager = LivePositionManager()
        bot_orchestrator = AutomationBotOrchestrator(
            workspace_id=workspace.id,
            radar=radar,
            execution_engine=execution_engine,
            calendar_service=calendar_service,
            position_manager=position_manager,
        )
        alert_engine = PriceAlertEngine()

        runtime = WorkspaceRuntime(
            workspace_id=workspace.id,
            broker=broker,
            symbol_mapper=symbol_mapper,
            portfolio=portfolio,
            risk_engine=risk_engine,
            execution_engine=execution_engine,
            position_manager=position_manager,
            bot_orchestrator=bot_orchestrator,
            alert_engine=alert_engine,
            strategy_registry=registry,
            strategy_coordinator=coordinator,
            intelligence=intelligence,
            radar=radar,
            calendar_service=calendar_service,
            news_service=news_service,
            ai_analyst=ai_analyst,
            analytics=analytics,
            journal=journal,
        )
        self._runtimes[workspace.id] = runtime
        return runtime
