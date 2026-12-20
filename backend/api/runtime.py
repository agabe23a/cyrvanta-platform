"""Per-workspace isolated trading runtime container (broker, risk, radar, real data & AI)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from backend.config import Settings
from backend.database.models import (
    BrokerConnectionModel,
    RiskConfigModel,
    TradeAuditLogModel,
    TradeOrderModel,
    WorkspaceModel,
)
from backend.database.runtime_store import (
    append_hash_chain_row,
    hydrate_passport_ledger,
    load_adaptive_learner_state,
    load_bot_config,
    load_guardrail_rows,
    load_hybrid_copilot_state,
    load_live_closed_trades,
    load_price_alerts,
    load_proposals,
    load_scalp_burst_state,
    load_session_shield_state,
    load_shadow_playbook_state,
    load_simulated_broker_state,
    load_specialist_desks_state,
    record_risk_watermark_close,
    save_adaptive_learner_state,
    save_hybrid_copilot_state,
    save_live_closed_trade,
    save_scalp_burst_state,
    save_session_shield_state,
    save_shadow_playbook_state,
    save_simulated_broker_state,
    save_specialist_desks_state,
    sync_risk_watermark,
)
from shared.constants.markets import (
    ALL_GLOBAL_INSTRUMENTS,
    AccountLotMode,
    AutonomyMode,
    OrderStatus,
    Timeframe,
    TradingEnvironment,
)
from shared.models.trading import ClosedTrade, OHLCVBar
from shared.utilities.crypto import CredentialCipher
from shared.utilities.exceptions import BrokerConnectionError
from shared.utilities.logging import get_logger
from trading.analytics.journal import TradingIntelligenceJournal
from trading.analytics.metrics import AnalyticsEngine
from trading.analytics.passport import VerifiedPassportLedger
from trading.analytics.shadow_playbook import ShadowPlaybookEngine
from trading.analytics.trade_autopsy import TradeAutopsyEngine
from trading.backtesting.monte_carlo import MonteCarloSurvivalSimulator
from trading.backtesting.walk_forward import WalkForwardValidator
from trading.brokers.base import BrokerAdapter
from trading.brokers.execution_router import SmartBrokerXRayRouter
from trading.brokers.mt5.bridge_client import MT5BridgeClient
from trading.brokers.mt5.cloud_mt5_adapter import CloudMT5BridgeAdapter
from trading.brokers.multi_broker import OandaV20DemoAdapter
from trading.brokers.simulated_demo import SimulatedDemoBrokerAdapter
from trading.economic_calendar.providers import (
    DemoReferenceCalendarProvider,
    EconomicCalendarProvider,
    FailoverEconomicCalendarProvider,
    FairEconomyCalendarAdapter,
    FinanceCalendarAdapter,
    FinnhubEconomicCalendarAdapter,
    FMPCalendarAdapter,
    FREDMacroAdapter,
    TradingEconomicsAdapter,
)
from trading.economic_calendar.service import EconomicCalendarService
from trading.execution.audit import TradeAuditLedger
from trading.execution.bot_runner import AutomationBotOrchestrator
from trading.execution.engine import ExecutionEngine
from trading.execution.hybrid_copilot import HybridCopilotEngine
from trading.execution.position_manager import LivePositionManager
from trading.execution.scalp_burst import SmartScalpBurstEngine
from trading.execution.session_shield import SessionLiquidityShield
from trading.intelligence.ai_analyst import AIMarketAnalyst
from trading.intelligence.devils_advocate import DevilsAdvocateEngine
from trading.intelligence.radar import CyrvantaRadar
from trading.intelligence.regime import MarketIntelligenceEngine
from trading.market_data.alerts import PriceAlertEngine
from trading.market_data.fx_rates import (
    ExchangeRateAPIProvider,
    FrankfurterProvider,
    FXConverterRouter,
)
from trading.market_data.historical import generate_synthetic_bars_for_symbol
from trading.market_data.providers import (
    AlphaVantageProvider,
    BaseExternalMarketProvider,
    FinnhubMarketProvider,
    ITickMarketProvider,
    MarketDataFailoverRouter,
    TwelveDataProvider,
)
from trading.market_data.symbol_mapper import BrokerSymbolMapper
from trading.market_data.validator import DataValidator
from trading.news_intelligence.service import NewsIntelligenceService
from trading.portfolio.allocator import PortfolioAllocationEngine
from trading.portfolio.manager import PortfolioManager
from trading.risk_engine.correlation_shield import CrossAssetCorrelationShield
from trading.risk_engine.custom_guardrails import CustomGuardrailEvaluator
from trading.risk_engine.engine import RiskEngine
from trading.risk_engine.limits import KillSwitchState, RiskLimits
from trading.risk_engine.macro_shock import MacroShockSimulator
from trading.strategies.adaptive_learner import AdaptiveStrategyLearner
from trading.strategies.meta_allocator import RegimeAdaptiveMetaAllocator
from trading.strategies.registry import StrategyCoordinator, StrategyRegistry
from trading.strategies.specialist_desks import SpecialistDesksCoordinator
from trading.strategies.voting_engine import MultiTimeframeVotingEngine

logger = get_logger(__name__)
_SHARED_DEMO_FALLBACK: SimulatedDemoBrokerAdapter | None = None
_SHARED_DEMO_FALLBACK_LOCK = threading.Lock()


def _get_shared_demo_fallback() -> SimulatedDemoBrokerAdapter:
    """Shared read-only synthetic bar fallback so offline brokers never rebuild 112 pairs per call."""
    global _SHARED_DEMO_FALLBACK
    if _SHARED_DEMO_FALLBACK is not None:
        return _SHARED_DEMO_FALLBACK
    with _SHARED_DEMO_FALLBACK_LOCK:
        if _SHARED_DEMO_FALLBACK is None:
            _SHARED_DEMO_FALLBACK = SimulatedDemoBrokerAdapter()
    return _SHARED_DEMO_FALLBACK

MT5_BRIDGE_TYPES: frozenset[str] = frozenset(
    {
        "mt5_bridge",
        "mt5_live",
        "xm_mt5_demo",
        "xm_mt5_live",
        "hfm_mt5_demo",
        "hfm_mt5_live",
        "pepperstone_demo",
        "pepperstone_live",
        "ic_markets_demo",
        "ic_markets_live",
        "fp_markets_demo",
        "fp_markets_live",
        "tickmill_demo",
        "tickmill_live",
    }
)
CLOUD_MT5_TYPES: frozenset[str] = frozenset({"cloud_mt5_demo", "cloud_mt5_live"})
OANDA_TYPES: frozenset[str] = frozenset({"oanda_demo", "oanda_live"})


@dataclass
class WorkspaceRuntime:
    workspace_id: str
    broker: BrokerAdapter
    symbol_mapper: BrokerSymbolMapper
    portfolio: PortfolioManager
    portfolio_allocator: PortfolioAllocationEngine
    data_validator: DataValidator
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
    # Multi-Provider Data, Governance & Quantitative Engines
    market_data_router: MarketDataFailoverRouter
    fx_converter: FXConverterRouter
    fred_adapter: FREDMacroAdapter
    passport_ledger: VerifiedPassportLedger
    meta_allocator: RegimeAdaptiveMetaAllocator
    devils_advocate: DevilsAdvocateEngine
    guardrails: CustomGuardrailEvaluator
    monte_carlo: MonteCarloSurvivalSimulator
    walk_forward: WalkForwardValidator
    broker_xray: SmartBrokerXRayRouter
    correlation_shield: CrossAssetCorrelationShield
    trade_autopsy: TradeAutopsyEngine
    adaptive_learner: AdaptiveStrategyLearner
    voting_engine: MultiTimeframeVotingEngine
    specialist_desks: SpecialistDesksCoordinator
    shadow_playbook: ShadowPlaybookEngine
    hybrid_copilot: HybridCopilotEngine
    scalp_burst: SmartScalpBurstEngine
    session_shield: SessionLiquidityShield
    macro_shock: MacroShockSimulator
    active_prop_profile_id: str = "standard_desk"
    active_broker_connection_id: str | None = None
    hydrated_from_db: bool = False
    closed_trades: list[ClosedTrade] = field(default_factory=list)
    lock: threading.RLock = field(default_factory=threading.RLock)

    def get_closed_trades(self) -> list[ClosedTrade]:
        if isinstance(self.broker, SimulatedDemoBrokerAdapter):
            return list(self.broker.closed_trades)
        return list(self.closed_trades)

    def get_equity_baseline(self, fallback: float = 10_000.0) -> float:
        """Compute true starting capital (excluding already-realized PnL) to avoid double counting."""
        try:
            acct = self.broker.get_account_snapshot(workspace_id=self.workspace_id)
            if acct.balance_usd > 0:
                realized_sum = sum(t.net_pnl_usd for t in self.get_closed_trades())
                inferred_initial = round(float(acct.balance_usd) - realized_sum, 2)
                if inferred_initial > 0:
                    return inferred_initial
                return float(acct.balance_usd)
        except Exception as exc:
            logger.debug("Using fallback equity baseline for %s: %s", self.workspace_id, exc)
        return fallback

    def get_bars_resilient(
        self,
        symbol: str,
        timeframe: Timeframe,
        *,
        limit: int = 120,
    ) -> list[OHLCVBar]:
        """Fetch historical bars from active broker with failover to market_data_router."""
        sym = symbol.upper().replace("/", "")
        try:
            bars = self.broker.get_historical_bars(sym, timeframe, limit=limit)
            if bars:
                return bars
        except Exception as exc:
            logger.debug("Broker bar fetch failed on %s (%s): %s", sym, self.broker.broker_name, exc)

        res = self.market_data_router.get_candles_with_failover(sym, timeframe, limit=limit)
        ext_bars = res.get("bars") or []
        if ext_bars:
            return list(ext_bars)

        if self.bot_orchestrator.environment == TradingEnvironment.DEMO:
            return _get_shared_demo_fallback().get_historical_bars(sym, timeframe, limit=limit)
        raise BrokerConnectionError(
            f"Historical market bars unavailable for {sym} on live broker {self.broker.broker_name}.",
            retryable=True,
        )

    def resolve_research_bars(
        self,
        *,
        symbol: str,
        num_bars: int,
        seed: int,
        data_source: str = "auto",
    ) -> tuple[list[OHLCVBar], str, bool]:
        """Load real broker/provider historical candles when available, with honest synthetic provenance."""
        sym = symbol.upper().replace("/", "")
        if data_source != "synthetic_reference":
            # 1. Try active external broker historical candles first (MT5 / OANDA / Cloud MT5)
            if not isinstance(self.broker, SimulatedDemoBrokerAdapter):
                try:
                    ext_bars = self.broker.get_historical_bars(sym, Timeframe.M15, limit=min(2000, num_bars))
                    if len(ext_bars) >= 250:
                        return ext_bars, f"broker:{self.broker.broker_name}", False
                except Exception as exc:
                    logger.debug("Research broker bars skipped on %s: %s", sym, exc)

            # 2. Try live multi-provider market-data failover router
            try:
                res = self.market_data_router.get_candles_with_failover(
                    sym, Timeframe.M15, limit=min(1000, num_bars)
                )
                prov_bars = list(res.get("bars") or [])
                if len(prov_bars) >= 250:
                    return prov_bars, f"provider:{res.get('provider', 'market_data')}", False
            except Exception as exc:
                logger.debug("Research provider bars skipped on %s: %s", sym, exc)

            if data_source == "broker_or_live":
                raise BrokerConnectionError(
                    f"Real historical M15 candles (<250 bars available) unavailable for {sym}. "
                    "Use data_source='auto' or 'synthetic_reference' or connect an active broker/data key.",
                    retryable=True,
                )

        bars = generate_synthetic_bars_for_symbol(sym, num_bars=num_bars, seed=seed)
        return bars, "synthetic_reference", True


class TradingRuntimeManager:
    """Manages tenant-isolated trading runtimes keyed by workspace_id with shared API quota routers."""

    def __init__(
        self,
        settings: Settings,
        *,
        observatory: Any | None = None,
        session_factory: Any | None = None,
    ) -> None:
        self._settings = settings
        self._observatory = observatory
        self._session_factory = session_factory
        self._runtimes: dict[str, WorkspaceRuntime] = {}
        # Share external market-data & FX-rate quota routers across workspaces to protect free quotas
        self.shared_market_router = self._create_market_data_router()
        self.shared_fx_converter = FXConverterRouter(
            frankfurter=FrankfurterProvider(),
            exchangerate_api=ExchangeRateAPIProvider(api_key=settings.exchange_rate_api_key),
        )
        self.shared_fred = FREDMacroAdapter(api_key=settings.fred_api_key)

    def _create_market_data_router(self) -> MarketDataFailoverRouter:
        providers: list[BaseExternalMarketProvider] = [
            TwelveDataProvider(api_key=self._settings.twelve_data_api_key),
            FinnhubMarketProvider(api_key=self._settings.finnhub_api_key),
            ITickMarketProvider(api_key=self._settings.itick_api_key),
            AlphaVantageProvider(api_key=self._settings.alpha_vantage_api_key),
        ]
        return MarketDataFailoverRouter(providers)

    def _create_broker(self) -> BrokerAdapter:
        if self._settings.broker_adapter == "mt5_bridge":
            return MT5BridgeClient(
                base_url=self._settings.mt5_bridge_url,
                api_key=self._settings.mt5_bridge_api_key,
                timeout_seconds=self._settings.mt5_bridge_timeout_seconds,
                demo_only_enforced=self._settings.mt5_demo_only_enforced,
            )
        if self._settings.broker_adapter == "cloud_mt5_demo":
            return CloudMT5BridgeAdapter(
                gateway_url=self._settings.cloud_mt5_gateway_url,
                account_id=self._settings.cloud_mt5_account_id,
                auth_token=self._settings.cloud_mt5_auth_token,
                demo_only_enforced=self._settings.mt5_demo_only_enforced,
                timeout_seconds=self._settings.mt5_bridge_timeout_seconds,
            )
        return SimulatedDemoBrokerAdapter()

    def _create_calendar_provider(self) -> EconomicCalendarProvider:
        live: list[EconomicCalendarProvider] = []
        if self._settings.trading_economics_api_key:
            live.append(TradingEconomicsAdapter(api_key=self._settings.trading_economics_api_key))
        if self._settings.fmp_api_key:
            live.append(FMPCalendarAdapter(api_key=self._settings.fmp_api_key))
        if self._settings.finance_calendar_api_key:
            live.append(
                FinanceCalendarAdapter(
                    api_key=self._settings.finance_calendar_api_key,
                    base_url=self._settings.finance_calendar_base_url,
                )
            )
        if self._settings.finnhub_api_key:
            live.append(FinnhubEconomicCalendarAdapter(api_key=self._settings.finnhub_api_key))
        if self._settings.app_env != "test" and self._settings.calendar_provider != "demo_reference":
            live.append(FairEconomyCalendarAdapter())

        if live and self._settings.calendar_provider != "demo_reference":
            return FailoverEconomicCalendarProvider(live, DemoReferenceCalendarProvider())
        return DemoReferenceCalendarProvider()

    def _decrypt_credentials(self, encrypted_blob: str | None) -> dict[str, Any]:
        if not encrypted_blob:
            return {}
        try:
            data = CredentialCipher(self._settings.encryption_key).decrypt_dict(encrypted_blob)
            return data if isinstance(data, dict) else {}
        except Exception as exc:
            logger.warning("Failed to decrypt stored broker credentials: %s", exc)
            return {}

    def apply_broker_connection(
        self,
        conn: BrokerConnectionModel | None,
        runtime: WorkspaceRuntime,
        *,
        workspace_env: TradingEnvironment = TradingEnvironment.DEMO,
        db: Session | None = None,
    ) -> str:
        """Bind an active stored broker connection onto a live WorkspaceRuntime.

        Demo workspaces ALWAYS enforce demo-only adapters and preserve offline
        SimulatedDemoBrokerAdapter fallback when preset bridges are not running.
        Live workspaces require `allow_live_trading=True` plus an active LIVE
        broker connection and NEVER silently fall back to simulated fills.
        """
        new_broker: BrokerAdapter | None = None
        routing_mode = "simulated_demo"

        if conn is None:
            new_broker = SimulatedDemoBrokerAdapter()
            if db is not None:
                saved = load_simulated_broker_state(db, runtime.workspace_id)
                if saved:
                    new_broker.import_state(saved)
        else:
            conn_env = TradingEnvironment(conn.environment)
            # Fail-closed guard: Demo workspace or globally disabled live trading NEVER attaches Live.
            if workspace_env == TradingEnvironment.DEMO or not self._settings.allow_live_trading:
                demo_only = True
                if conn_env == TradingEnvironment.LIVE:
                    # Staged Live broker while workspace still in DEMO: stay safely on Simulated Demo
                    routing_mode = "staged_live_while_workspace_demo"
                    if not isinstance(runtime.broker, SimulatedDemoBrokerAdapter):
                        new_broker = SimulatedDemoBrokerAdapter()
                        if db is not None:
                            saved = load_simulated_broker_state(db, runtime.workspace_id)
                            if saved:
                                new_broker.import_state(saved)
                elif conn.broker_type == "simulated_demo":
                    new_broker = SimulatedDemoBrokerAdapter()
                    if db is not None:
                        saved = load_simulated_broker_state(db, runtime.workspace_id)
                        if saved:
                            new_broker.import_state(saved)
                    routing_mode = "simulated_demo"
                elif conn.broker_type in OANDA_TYPES:
                    creds = self._decrypt_credentials(conn.encrypted_credentials)
                    acct_id = str(
                        creds.get("account_id") or creds.get("mt5_login") or creds.get("login") or ""
                    ).strip()
                    tok = str(creds.get("access_token") or creds.get("bridge_api_key") or "").strip()
                    base_url = str(creds.get("bridge_url") or "").strip() or None
                    if acct_id and tok:
                        new_broker = OandaV20DemoAdapter(
                            account_id=acct_id,
                            access_token=tok,
                            environment=TradingEnvironment.DEMO,
                            base_url=base_url,
                            demo_only_enforced=demo_only,
                        )
                        routing_mode = "oanda_demo"
                elif conn.broker_type in CLOUD_MT5_TYPES:
                    creds = self._decrypt_credentials(conn.encrypted_credentials)
                    acct_id = str(
                        creds.get("account_id")
                        or creds.get("mt5_login")
                        or creds.get("login")
                        or self._settings.cloud_mt5_account_id
                        or ""
                    ).strip()
                    tok = str(
                        creds.get("auth_token")
                        or creds.get("bridge_api_key")
                        or self._settings.cloud_mt5_auth_token
                        or ""
                    ).strip()
                    gw_url = str(creds.get("bridge_url") or self._settings.cloud_mt5_gateway_url).strip()
                    if acct_id and tok:
                        new_broker = CloudMT5BridgeAdapter(
                            gateway_url=gw_url,
                            account_id=acct_id,
                            auth_token=tok,
                            environment=TradingEnvironment.DEMO,
                            demo_only_enforced=demo_only,
                            timeout_seconds=self._settings.mt5_bridge_timeout_seconds,
                        )
                        routing_mode = "cloud_mt5_demo"
                elif conn.broker_type in MT5_BRIDGE_TYPES:
                    creds = self._decrypt_credentials(conn.encrypted_credentials)
                    bridge_url = str(creds.get("bridge_url") or "").strip()
                    bridge_key = str(
                        creds.get("bridge_api_key")
                        or creds.get("mt5_password")
                        or self._settings.mt5_bridge_api_key
                        or ""
                    ).strip()
                    if bridge_url:
                        candidate = MT5BridgeClient(
                            base_url=bridge_url,
                            api_key=bridge_key,
                            timeout_seconds=min(2.5, self._settings.mt5_bridge_timeout_seconds),
                            environment=TradingEnvironment.DEMO,
                            demo_only_enforced=True,
                        )
                        if candidate.health_check():
                            new_broker = candidate
                            routing_mode = "mt5_bridge_demo"
                        else:
                            routing_mode = "demo_preset_offline_fallback"
            else:
                # Active LIVE Workspace with allow_live_trading=True
                creds = self._decrypt_credentials(conn.encrypted_credentials)
                if conn.broker_type in OANDA_TYPES:
                    acct_id = str(
                        creds.get("account_id") or creds.get("mt5_login") or creds.get("login") or ""
                    ).strip()
                    tok = str(creds.get("access_token") or creds.get("bridge_api_key") or "").strip()
                    base_url = str(creds.get("bridge_url") or "").strip() or None
                    new_broker = OandaV20DemoAdapter(
                        account_id=acct_id,
                        access_token=tok,
                        environment=TradingEnvironment.LIVE,
                        base_url=base_url,
                        demo_only_enforced=False,
                    )
                    routing_mode = "oanda_live"
                elif conn.broker_type in CLOUD_MT5_TYPES:
                    acct_id = str(
                        creds.get("account_id")
                        or creds.get("mt5_login")
                        or creds.get("login")
                        or self._settings.cloud_mt5_account_id
                        or ""
                    ).strip()
                    tok = str(
                        creds.get("auth_token")
                        or creds.get("bridge_api_key")
                        or self._settings.cloud_mt5_auth_token
                        or ""
                    ).strip()
                    gw_url = str(creds.get("bridge_url") or self._settings.cloud_mt5_gateway_url).strip()
                    new_broker = CloudMT5BridgeAdapter(
                        gateway_url=gw_url,
                        account_id=acct_id,
                        auth_token=tok,
                        environment=TradingEnvironment.LIVE,
                        demo_only_enforced=False,
                        timeout_seconds=self._settings.mt5_bridge_timeout_seconds,
                    )
                    routing_mode = "cloud_mt5_live"
                elif conn.broker_type in MT5_BRIDGE_TYPES:
                    bridge_url = str(
                        creds.get("bridge_url") or self._settings.mt5_bridge_url or "http://127.0.0.1:8001"
                    ).strip()
                    bridge_key = str(
                        creds.get("bridge_api_key")
                        or creds.get("mt5_password")
                        or self._settings.mt5_bridge_api_key
                        or ""
                    ).strip()
                    new_broker = MT5BridgeClient(
                        base_url=bridge_url,
                        api_key=bridge_key,
                        timeout_seconds=self._settings.mt5_bridge_timeout_seconds,
                        environment=TradingEnvironment.LIVE,
                        demo_only_enforced=False,
                    )
                    routing_mode = "mt5_bridge_live"

        with runtime.lock:
            if new_broker is not None:
                runtime.broker = new_broker
                runtime.execution_engine.broker = new_broker
                runtime.radar.broker = new_broker
                if isinstance(new_broker, SimulatedDemoBrokerAdapter):
                    runtime.symbol_mapper = new_broker.symbol_mapper
                else:
                    runtime.symbol_mapper = BrokerSymbolMapper(available_symbols=list(ALL_GLOBAL_INSTRUMENTS))
                runtime.radar.symbol_mapper = runtime.symbol_mapper
            runtime.active_broker_connection_id = conn.id if conn else None
            runtime.bot_orchestrator.environment = workspace_env
            try:
                if runtime.broker.health_check():
                    runtime.portfolio.sync_from_broker(runtime.broker.get_open_positions())
            except Exception as exc:
                logger.debug("Initial portfolio sync skipped for offline broker: %s", exc)
        return routing_mode

    def hydrate_runtime(self, db: Session, runtime: WorkspaceRuntime) -> None:
        """Reload persisted bot config, proposals, price alerts, guardrails & hash chain after restart."""
        if runtime.hydrated_from_db:
            return
        ws_id = runtime.workspace_id
        ws_row = db.get(WorkspaceModel, ws_id)
        ws_env = TradingEnvironment(ws_row.trading_environment) if ws_row else TradingEnvironment.DEMO
        runtime.bot_orchestrator.environment = ws_env
        saved_cfg = load_bot_config(db, ws_id)
        if saved_cfg is not None:
            runtime.bot_orchestrator.config = saved_cfg
            runtime.position_manager.config = saved_cfg.position_management
        for prop in load_proposals(db, ws_id):
            runtime.bot_orchestrator._proposals[prop.proposal_id] = prop
        for alert in load_price_alerts(db, ws_id):
            runtime.alert_engine._alerts[alert.alert_id] = alert
        runtime.guardrails.load_rules(load_guardrail_rows(db, ws_id))
        hydrate_passport_ledger(db, ws_id, runtime.passport_ledger)
        # Restore persisted client_order_ids so duplicate-order idempotency survives restarts
        persisted_cids = list(
            db.scalars(
                select(TradeOrderModel.client_order_id)
                .where(TradeOrderModel.workspace_id == ws_id)
                .order_by(TradeOrderModel.created_at.desc())
                .limit(2000)
            ).all()
        )
        if persisted_cids:
            runtime.risk_engine.hydrate_seen_order_ids(list(reversed(persisted_cids)))
        seen_trade_ids = {t.trade_id for t in runtime.closed_trades}
        for ct in load_live_closed_trades(db, ws_id):
            if ct.trade_id not in seen_trade_ids:
                runtime.closed_trades.append(ct)
                seen_trade_ids.add(ct.trade_id)
        if isinstance(runtime.broker, SimulatedDemoBrokerAdapter):
            saved_broker = load_simulated_broker_state(db, ws_id)
            if saved_broker:
                runtime.broker.import_state(saved_broker)
                runtime.portfolio.sync_from_broker(runtime.broker.get_open_positions())
        active_conn = db.scalar(
            select(BrokerConnectionModel).where(
                BrokerConnectionModel.workspace_id == ws_id,
                BrokerConnectionModel.is_active.is_(True),
            )
        )
        if active_conn is not None:
            self.apply_broker_connection(active_conn, runtime, workspace_env=ws_env, db=db)
        saved_learner = load_adaptive_learner_state(db, ws_id)
        if saved_learner:
            runtime.adaptive_learner.import_state(saved_learner)
        saved_desks = load_specialist_desks_state(db, ws_id)
        if saved_desks:
            runtime.specialist_desks.import_state(saved_desks)
        saved_shadow = load_shadow_playbook_state(db, ws_id)
        if saved_shadow:
            runtime.shadow_playbook.import_state(saved_shadow)
        saved_copilot = load_hybrid_copilot_state(db, ws_id)
        if saved_copilot:
            runtime.hybrid_copilot.import_state(saved_copilot)
        saved_bursts = load_scalp_burst_state(db, ws_id)
        if saved_bursts:
            runtime.scalp_burst.import_state(saved_bursts)
        saved_shield = load_session_shield_state(db, ws_id)
        if saved_shield:
            runtime.session_shield.import_state(saved_shield)
        runtime.hydrated_from_db = True

    def persist_broker_state(self, db: Session, runtime: WorkspaceRuntime) -> None:
        """Persist simulated demo open positions, balance & closed trades to SQLAlchemy."""
        if isinstance(runtime.broker, SimulatedDemoBrokerAdapter):
            save_simulated_broker_state(db, runtime.workspace_id, runtime.broker.export_state())

    def persist_intelligence_state(self, db: Session, runtime: WorkspaceRuntime) -> None:
        """Persist Adaptive Learner, Specialist Desk, Shadow Playbook, Hybrid Copilot & Session Shield."""
        save_adaptive_learner_state(db, runtime.workspace_id, runtime.adaptive_learner.export_state())
        save_specialist_desks_state(db, runtime.workspace_id, runtime.specialist_desks.export_state())
        save_shadow_playbook_state(db, runtime.workspace_id, runtime.shadow_playbook.export_state())
        save_hybrid_copilot_state(db, runtime.workspace_id, runtime.hybrid_copilot.export_state())
        save_scalp_burst_state(db, runtime.workspace_id, runtime.scalp_burst.export_state())
        save_session_shield_state(db, runtime.workspace_id, runtime.session_shield.export_state())

    def record_order_outcome(
        self,
        db: Session,
        rt: WorkspaceRuntime,
        workspace: WorkspaceModel,
        *,
        order: Any,
        approval: Any,
        report: Any,
        audit: Any,
        event_type: str = "order_executed",
        desk_id: str | None = None,
        summary: str | None = None,
        position_id_hint: str | None = None,
        extra_passport_payload: dict[str, Any] | None = None,
    ) -> str:
        """Single authoritative persistence + Passport + Shadow Playbook hook for any order path."""
        from trading.strategies.specialist_desks import resolve_desk_for_strategy

        resolved_desk = desk_id or resolve_desk_for_strategy(order.strategy_id)
        db.add(
            TradeOrderModel(
                workspace_id=workspace.id,
                client_order_id=order.client_order_id,
                broker_order_id=report.broker_order_id,
                risk_approval_id=approval.approval_id,
                symbol=order.symbol,
                side=order.side.value,
                order_type=order.order_type.value,
                requested_lots=report.requested_lots,
                filled_lots=report.filled_lots,
                requested_price=report.requested_price,
                fill_price=report.fill_price,
                stop_loss=order.stop_loss,
                take_profit=order.take_profit,
                slippage_pips=report.slippage_pips,
                commission_usd=report.commission_usd,
                status=report.status.value,
                strategy_id=order.strategy_id,
                strategy_version=order.strategy_version,
                desk_id=resolved_desk,
                environment=workspace.trading_environment,
            )
        )
        db.add(
            TradeAuditLogModel(
                workspace_id=workspace.id,
                client_order_id=order.client_order_id,
                strategy_id=order.strategy_id,
                strategy_version=order.strategy_version,
                accepted=approval.approved,
                record_json=audit.model_dump_json(),
            )
        )
        db.commit()

        payload: dict[str, Any] = {
            "client_order_id": order.client_order_id,
            "symbol": order.symbol,
            "side": order.side.value,
            "desk_id": resolved_desk,
            "approved": approval.approved,
            "filled_lots": report.filled_lots,
            "fill_price": report.fill_price,
            "audit_id": audit.audit_id,
        }
        if extra_passport_payload:
            payload.update(extra_passport_payload)

        status_label = "APPROVED" if approval.approved else "REJECTED"
        chain_entry = rt.passport_ledger.append(
            workspace_id=workspace.id,
            event_type=event_type if approval.approved else "order_rejected",
            payload=payload,
            summary=summary or f"{order.symbol} {order.side.value.upper()} ({status_label})",
        )
        append_hash_chain_row(db, chain_entry)

        if approval.approved:
            if report.status == OrderStatus.FILLED:
                rt.broker_xray.record_realized_fill(rt.broker.broker_name, report.slippage_pips)
                if abs(report.slippage_pips) > rt.risk_engine.limits.max_slippage_warning_pips:
                    slip_entry = rt.passport_ledger.append(
                        workspace_id=workspace.id,
                        event_type="slippage_warning",
                        payload={
                            "client_order_id": order.client_order_id,
                            "symbol": order.symbol,
                            "slippage_pips": report.slippage_pips,
                            "threshold_pips": rt.risk_engine.limits.max_slippage_warning_pips,
                        },
                        summary=(
                            f"High slippage {report.slippage_pips:+.2f}p on {order.symbol} "
                            f"(limit {rt.risk_engine.limits.max_slippage_warning_pips:.2f}p)"
                        ),
                    )
                    append_hash_chain_row(db, slip_entry)
            if report.fill_price and order.stop_loss and order.take_profit:
                open_pos = rt.broker.get_open_positions()
                pos_key = position_id_hint or (
                    open_pos[-1].position_id if open_pos else order.client_order_id
                )
                rt.shadow_playbook.register_entry(
                    trade_id=pos_key,
                    symbol=order.symbol,
                    side=order.side,
                    entry_price=report.fill_price,
                    stop_loss=order.stop_loss,
                    take_profit=order.take_profit,
                    lots=report.filled_lots,
                    environment=TradingEnvironment(workspace.trading_environment),
                )
            self.persist_broker_state(db, rt)
            self.persist_intelligence_state(db, rt)

        return str(chain_entry.entry_hash)

    def record_close_outcome(
        self,
        db: Session,
        rt: WorkspaceRuntime,
        workspace: WorkspaceModel,
        *,
        position_id: str,
    ) -> None:
        """Feed closed trade outcome into Throttle, Adaptive Learner, Desks, Shadow Playbook & DB."""
        from trading.strategies.specialist_desks import resolve_desk_for_strategy

        self.persist_broker_state(db, rt)
        last_closed: ClosedTrade | None = None
        if isinstance(rt.broker, SimulatedDemoBrokerAdapter) and rt.broker.closed_trades:
            # Match by position's recorded client_order_id or fall back cleanly without duplicating
            popped = rt.execution_engine.pop_closed_trade(position_id)
            if popped is not None:
                last_closed = next(
                    (
                        t
                        for t in reversed(rt.broker.closed_trades)
                        if t.client_order_id == popped.client_order_id
                    ),
                    popped,
                )
            else:
                last_closed = rt.broker.closed_trades[-1]
        else:
            last_closed = rt.execution_engine.pop_closed_trade(position_id)
            if last_closed is not None:
                rt.closed_trades.append(last_closed)
                save_live_closed_trade(db, workspace.id, last_closed)
                chain_entry = rt.passport_ledger.append(
                    workspace_id=workspace.id,
                    event_type="live_trade_closed",
                    payload=last_closed.model_dump(mode="json"),
                    summary=(
                        f"Closed {last_closed.symbol} {last_closed.side.value.upper()} "
                        f"Net ${last_closed.net_pnl_usd:+.2f}"
                    ),
                )
                append_hash_chain_row(db, chain_entry)

        if last_closed is not None:
            env = TradingEnvironment(workspace.trading_environment)
            drawdown_pct = 0.0
            try:
                acct = rt.broker.get_account_snapshot(workspace_id=workspace.id)
                drawdown_pct = acct.drawdown_pct
            except Exception as exc:
                logger.debug("Account drawdown lookup skipped on close for %s: %s", workspace.id, exc)
            rt.risk_engine.record_trade_outcome(
                is_win=last_closed.net_pnl_usd > 0,
                current_drawdown_pct=drawdown_pct,
                environment=env,
            )
            try:
                acct_eq = acct.equity_usd if "acct" in locals() and acct is not None else 0.0
                if acct_eq > 0:
                    record_risk_watermark_close(
                        db, workspace.id, env.value, last_closed.net_pnl_usd, acct_eq
                    )
            except Exception as exc:
                logger.debug("Watermark close update skipped for %s: %s", workspace.id, exc)
            rt.adaptive_learner.record_trade_outcome(
                symbol=last_closed.symbol,
                strategy_id=last_closed.strategy_id,
                r_multiple=last_closed.r_multiple,
                net_pnl_usd=last_closed.net_pnl_usd,
                environment=env,
            )
            rt.specialist_desks.record_trade_outcome(
                desk_id=resolve_desk_for_strategy(last_closed.strategy_id),
                net_pnl_usd=last_closed.net_pnl_usd,
                r_multiple=last_closed.r_multiple,
                environment=env,
            )
            rt.shadow_playbook.close_trade(
                trade_id=position_id,
                actual_exit_price=last_closed.exit_price,
                realized_pnl_usd=last_closed.net_pnl_usd,
                environment=env,
            )
            self.persist_intelligence_state(db, rt)

    def sync_external_broker_trades(
        self,
        db: Session,
        rt: WorkspaceRuntime,
        workspace: WorkspaceModel,
    ) -> int:
        """Import mid-session closed deals from external brokers (OANDA/MT5) into analytics & risk."""
        from trading.strategies.specialist_desks import resolve_desk_for_strategy

        if isinstance(rt.broker, SimulatedDemoBrokerAdapter):
            return 0
        try:
            recent = rt.broker.get_recent_closed_trades(limit=50)
        except Exception as exc:
            logger.debug("External closed-trade sync skipped for %s: %s", workspace.id, exc)
            return 0
        if not recent:
            return 0

        seen = {
            (t.client_order_id, t.symbol, int(t.closed_at.timestamp()), round(t.exit_price, 6))
            for t in rt.closed_trades
        }
        env = TradingEnvironment(workspace.trading_environment)
        imported = 0
        drawdown_pct = 0.0
        try:
            acct = rt.broker.get_account_snapshot(workspace_id=workspace.id)
            drawdown_pct = acct.drawdown_pct
        except Exception as exc:
            logger.debug("External sync drawdown snapshot unavailable: %s", exc)

        for ct in recent:
            sig = (ct.client_order_id, ct.symbol, int(ct.closed_at.timestamp()), round(ct.exit_price, 6))
            if sig in seen:
                continue
            seen.add(sig)
            rt.closed_trades.append(ct)
            save_live_closed_trade(db, workspace.id, ct)
            chain_entry = rt.passport_ledger.append(
                workspace_id=workspace.id,
                event_type="external_trade_synced",
                payload=ct.model_dump(mode="json"),
                summary=f"Synced {ct.symbol} {ct.side.value.upper()} Net ${ct.net_pnl_usd:+.2f}",
            )
            append_hash_chain_row(db, chain_entry)
            rt.risk_engine.record_trade_outcome(
                is_win=ct.net_pnl_usd > 0,
                current_drawdown_pct=drawdown_pct,
                environment=env,
            )
            try:
                acct_eq = acct.equity_usd if "acct" in locals() and acct is not None else 0.0
                if acct_eq > 0:
                    record_risk_watermark_close(db, workspace.id, env.value, ct.net_pnl_usd, acct_eq)
            except Exception as exc:
                logger.debug("Watermark external sync update skipped: %s", exc)
            rt.adaptive_learner.record_trade_outcome(
                symbol=ct.symbol,
                strategy_id=ct.strategy_id,
                r_multiple=ct.r_multiple,
                net_pnl_usd=ct.net_pnl_usd,
                environment=env,
            )
            rt.specialist_desks.record_trade_outcome(
                desk_id=resolve_desk_for_strategy(ct.strategy_id),
                net_pnl_usd=ct.net_pnl_usd,
                r_multiple=ct.r_multiple,
                environment=env,
            )
            imported += 1

        if imported > 0:
            self.persist_intelligence_state(db, rt)
        return imported

    def find_passport(self, passport_id: str):
        for rt in self._runtimes.values():
            found = rt.passport_ledger.get_passport(passport_id)
            if found is not None:
                return found
        return None

    def get_or_create(
        self,
        workspace: WorkspaceModel,
        risk_config: RiskConfigModel | None = None,
        db: Session | None = None,
    ) -> WorkspaceRuntime:
        if workspace.id in self._runtimes:
            rt = self._runtimes[workspace.id]
            rt.bot_orchestrator.environment = TradingEnvironment(workspace.trading_environment)
            rt.risk_engine.limits.allow_live_trading = self._settings.allow_live_trading
            if db is not None and not rt.hydrated_from_db:
                self.hydrate_runtime(db, rt)
            return rt

        limits = (
            RiskLimits(
                max_per_trade_pct=risk_config.max_per_trade_pct,
                max_daily_loss_pct=risk_config.max_daily_loss_pct,
                max_weekly_loss_pct=getattr(risk_config, "max_weekly_loss_pct", 6.0),
                max_drawdown_pct=risk_config.max_drawdown_pct,
                max_exposure_pct=risk_config.max_exposure_pct,
                max_single_instrument_exposure_pct=risk_config.max_single_instrument_exposure_pct,
                max_currency_concentration_pct=getattr(risk_config, "max_currency_concentration_pct", 25.0),
                max_strategy_exposure_pct=getattr(risk_config, "max_strategy_exposure_pct", 25.0),
                max_correlation_threshold=getattr(risk_config, "max_correlation_threshold", 0.80),
                leverage=getattr(risk_config, "leverage", 30.0),
                max_open_positions=risk_config.max_open_positions,
                max_position_lots=risk_config.max_position_lots,
                min_risk_reward=risk_config.min_risk_reward,
                max_spread_pips=risk_config.max_spread_pips,
                max_data_age_seconds=risk_config.max_data_age_seconds,
                duplicate_cooldown_seconds=risk_config.duplicate_cooldown_seconds,
                account_currency=risk_config.account_currency,
                account_lot_mode=AccountLotMode(risk_config.account_lot_mode),
                adaptive_micro_sizing=risk_config.adaptive_micro_sizing,
                drawdown_throttle_enabled=risk_config.drawdown_throttle_enabled,
                drawdown_throttle_trigger_pct=risk_config.drawdown_throttle_trigger_pct,
                drawdown_throttle_min_scale_pct=risk_config.drawdown_throttle_min_scale_pct,
                max_total_open_risk_pct=risk_config.max_total_open_risk_pct,
                max_consecutive_losses=risk_config.max_consecutive_losses,
                loss_streak_pause_minutes=risk_config.loss_streak_pause_minutes,
                economic_blackout_enabled=bool(getattr(risk_config, "economic_blackout_enabled", True)),
                economic_pre_event_minutes=int(getattr(risk_config, "economic_pre_event_minutes", 15)),
                economic_post_event_minutes=int(getattr(risk_config, "economic_post_event_minutes", 15)),
                max_spread_to_sl_ratio=getattr(risk_config, "max_spread_to_sl_ratio", 0.45),
                rollover_guard_enabled=bool(getattr(risk_config, "rollover_guard_enabled", False)),
                market_hours_guard_enabled=bool(getattr(risk_config, "market_hours_guard_enabled", False)),
                volatility_scaling_enabled=bool(getattr(risk_config, "volatility_scaling_enabled", False)),
                enforce_margin_sufficiency=bool(getattr(risk_config, "enforce_margin_sufficiency", True)),
                max_slippage_warning_pips=getattr(risk_config, "max_slippage_warning_pips", 2.0),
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
            symbol_mapper = BrokerSymbolMapper(available_symbols=list(ALL_GLOBAL_INSTRUMENTS))

        portfolio = PortfolioManager(leverage=limits.leverage)
        portfolio_allocator = PortfolioAllocationEngine()
        data_validator = DataValidator(
            max_data_age_seconds=limits.max_data_age_seconds,
            max_spread_pips=limits.max_spread_pips,
        )
        risk_engine = RiskEngine(limits=limits, kill_switch=kill_switch)
        audit_ledger = TradeAuditLedger()
        session_shield = SessionLiquidityShield()
        calendar_service = EconomicCalendarService(
            provider=self._create_calendar_provider(),
            pre_event_blackout_minutes=limits.economic_pre_event_minutes,
            post_event_blackout_minutes=limits.economic_post_event_minutes,
        )
        correlation_shield = CrossAssetCorrelationShield()
        guardrails = CustomGuardrailEvaluator()
        intelligence = MarketIntelligenceEngine()
        execution_engine = ExecutionEngine(
            broker=broker,
            risk_engine=risk_engine,
            portfolio=portfolio,
            audit_ledger=audit_ledger,
            session_shield=session_shield,
            calendar_service=calendar_service,
            correlation_shield=correlation_shield,
            guardrails=guardrails,
            fx_converter=self.shared_fx_converter,
            data_validator=data_validator,
            portfolio_allocator=portfolio_allocator,
            intelligence=intelligence,
            observatory=self._observatory,
        )
        registry = StrategyRegistry()
        coordinator = StrategyCoordinator(registry)
        radar = CyrvantaRadar(
            broker=broker,
            symbol_mapper=symbol_mapper,
            coordinator=coordinator,
            intelligence=intelligence,
        )
        news_service = NewsIntelligenceService(finnhub_api_key=self._settings.finnhub_api_key)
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
            environment=TradingEnvironment(workspace.trading_environment),
        )
        alert_engine = PriceAlertEngine()
        adaptive_learner = AdaptiveStrategyLearner()
        voting_engine = MultiTimeframeVotingEngine(
            coordinator=coordinator,
            intelligence=intelligence,
            learner=adaptive_learner,
        )
        specialist_desks = SpecialistDesksCoordinator()

        runtime = WorkspaceRuntime(
            workspace_id=workspace.id,
            broker=broker,
            symbol_mapper=symbol_mapper,
            portfolio=portfolio,
            portfolio_allocator=portfolio_allocator,
            data_validator=data_validator,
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
            market_data_router=self.shared_market_router,
            fx_converter=self.shared_fx_converter,
            fred_adapter=self.shared_fred,
            passport_ledger=VerifiedPassportLedger(signing_key=self._settings.encryption_key),
            meta_allocator=RegimeAdaptiveMetaAllocator(),
            devils_advocate=DevilsAdvocateEngine(),
            guardrails=guardrails,
            monte_carlo=MonteCarloSurvivalSimulator(),
            walk_forward=WalkForwardValidator(risk_limits=limits),
            broker_xray=SmartBrokerXRayRouter(),
            correlation_shield=correlation_shield,
            trade_autopsy=TradeAutopsyEngine(),
            adaptive_learner=adaptive_learner,
            voting_engine=voting_engine,
            specialist_desks=specialist_desks,
            shadow_playbook=ShadowPlaybookEngine(),
            hybrid_copilot=HybridCopilotEngine(),
            scalp_burst=SmartScalpBurstEngine(),
            session_shield=session_shield,
            macro_shock=MacroShockSimulator(),
        )
        runtime.radar.bar_fetcher = lambda sym, tf, lim: runtime.get_bars_resilient(sym, tf, limit=lim)
        runtime.execution_engine.bar_fetcher = lambda sym, tf, lim: runtime.get_bars_resilient(
            sym, tf, limit=lim
        )
        if self._session_factory is not None:
            sf = self._session_factory

            def _enrich_account(ws_key: str, acct_snap: Any) -> Any:
                with sf() as s:
                    return sync_risk_watermark(s, ws_key, acct_snap)

            runtime.execution_engine.account_enricher = _enrich_account
        if db is not None:
            self.hydrate_runtime(db, runtime)
        self._runtimes[workspace.id] = runtime
        return runtime
