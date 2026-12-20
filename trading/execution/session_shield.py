"""Session & Liquidity Auto-De-Risker ("London Fix, NY Cut & Rollover Shield")."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from shared.utilities.time_utils import ensure_utc, utc_now


class SessionShieldConfig(BaseModel):
    """Configuration for deterministic liquidity-window scaling and rollover protection."""

    enabled: bool = False  # Opt-in automatic size scaling; window countdowns & advisories always run
    avoid_rollover_window: bool = False  # 21:50–22:15 UTC daily rollover liquidity trough
    scale_london_fix: bool = True  # 15:50–16:10 UTC WMR London Fix execution risk window
    scale_ny_cut: bool = True  # 14:50–15:05 UTC NY FX Options Expiry Cut (10:00 EST / ~15:00 UTC)
    sunday_open_cooldown_minutes: int = Field(default=30, ge=0, le=120)
    friday_late_cutoff_enabled: bool = True  # Friday >= 20:00 UTC thin weekend liquidity
    quiet_hour_scale: float = Field(default=0.75, ge=0.25, le=1.0)
    fix_window_scale: float = Field(default=0.50, ge=0.25, le=1.0)


def _minutes_until_utc_time(ref: datetime, target_hour: int, target_minute: int) -> int:
    target = ref.replace(hour=target_hour, minute=target_minute, second=0, microsecond=0)
    if target < ref:
        target += timedelta(days=1)
    return int(round((target - ref).total_seconds() / 60.0))


class SessionLiquidityShield:
    """Computes live liquidity-window multipliers and transition advisories."""

    def __init__(self, config: SessionShieldConfig | None = None) -> None:
        self.config = config or SessionShieldConfig()

    def update_config(self, patch: dict[str, Any]) -> SessionShieldConfig:
        merged = self.config.model_dump()
        merged.update(patch)
        self.config = SessionShieldConfig(**merged)
        return self.config

    def evaluate(
        self,
        *,
        now: datetime | None = None,
        symbol: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate current UTC window and return risk_multiplier + diagnostic metadata."""
        from shared.constants.markets import AssetClass, get_instrument_spec

        ref = ensure_utc(now).astimezone(UTC) if now is not None else utc_now().astimezone(UTC)
        if symbol:
            try:
                spec = get_instrument_spec(symbol)
                if spec.asset_class == AssetClass.DIGITAL_ASSETS:
                    return {
                        "enabled": self.config.enabled,
                        "status": "CLEAR",
                        "risk_multiplier": 1.0,
                        "raw_multiplier": 1.0,
                        "active_windows": [],
                        "reasons": ["24/7 digital asset exempt from FX rollover/fix session cuts."],
                        "countdowns": {
                            "minutes_to_ny_cut": _minutes_until_utc_time(ref, 14, 50),
                            "minutes_to_london_fix": _minutes_until_utc_time(ref, 15, 50),
                            "minutes_to_rollover": _minutes_until_utc_time(ref, 21, 50),
                        },
                        "evaluated_at_utc": ref.isoformat(),
                    }
            except KeyError:
                pass
        minute_of_day = ref.hour * 60 + ref.minute
        weekday = ref.weekday()  # Mon=0 .. Sun=6

        active_windows: list[str] = []
        raw_multiplier = 1.0
        reasons: list[str] = []

        in_rollover = (21 * 60 + 50) <= minute_of_day <= (22 * 60 + 15)
        if in_rollover:
            active_windows.append("daily_rollover_2200_utc")
            if self.config.avoid_rollover_window:
                raw_multiplier = 0.0
                reasons.append("Daily broker rollover liquidity trough (21:50-22:15 UTC) blocked.")
            else:
                raw_multiplier = min(raw_multiplier, self.config.quiet_hour_scale)
                reasons.append("Rollover window active: thinner liquidity.")

        in_london_fix = (15 * 60 + 50) <= minute_of_day <= (16 * 60 + 10)
        if in_london_fix and self.config.scale_london_fix:
            active_windows.append("london_1600_fix")
            raw_multiplier = min(raw_multiplier, self.config.fix_window_scale)
            reasons.append("WMR London 16:00 Fix active: institutional fixing volatility window.")

        in_ny_cut = (14 * 60 + 50) <= minute_of_day <= (15 * 60 + 5)
        if in_ny_cut and self.config.scale_ny_cut:
            active_windows.append("ny_options_cut_1500_utc")
            raw_multiplier = min(raw_multiplier, self.config.fix_window_scale)
            reasons.append("NY FX Options Cut (15:00 UTC) active: option strike pinning volatility.")

        if weekday == 6 and (22 * 60) <= minute_of_day < (
            22 * 60 + self.config.sunday_open_cooldown_minutes
        ):
            active_windows.append("sunday_market_open")
            raw_multiplier = min(raw_multiplier, self.config.fix_window_scale)
            reasons.append("Sunday FX open gap cooldown active.")

        if weekday == 4 and minute_of_day >= (20 * 60) and self.config.friday_late_cutoff_enabled:
            active_windows.append("friday_late_liquidity")
            raw_multiplier = min(raw_multiplier, self.config.quiet_hour_scale)
            reasons.append("Late Friday session before weekend close: thinning liquidity.")

        if not active_windows and (21 * 60) <= minute_of_day <= (22 * 60 + 59):
            active_windows.append("off_peak_rollover_transition")
            raw_multiplier = min(raw_multiplier, self.config.quiet_hour_scale)
            reasons.append("Off-peak transition hours: lighter top-of-book depth.")

        multiplier = raw_multiplier if self.config.enabled else 1.0

        if multiplier <= 0.0:
            shield_status = "BLOCKED"
        elif multiplier < 1.0:
            shield_status = "REDUCED_SIZE"
        elif not self.config.enabled and raw_multiplier < 1.0:
            shield_status = "ADVISORY_WINDOW"
        else:
            shield_status = "FULL_SIZE"

        upcoming: list[dict[str, Any]] = [
            {"event": "NY FX Options Cut (15:00 UTC)", "minutes_away": _minutes_until_utc_time(ref, 15, 0)},
            {"event": "London WMR Fix (16:00 UTC)", "minutes_away": _minutes_until_utc_time(ref, 16, 0)},
            {"event": "Daily Rollover (22:00 UTC)", "minutes_away": _minutes_until_utc_time(ref, 22, 0)},
        ]
        upcoming.sort(key=lambda item: int(item["minutes_away"]))

        return {
            "evaluated_at": ref.isoformat(),
            "status": shield_status,
            "enforcement_active": self.config.enabled,
            "risk_multiplier": round(multiplier, 2),
            "recommended_multiplier": round(raw_multiplier, 2),
            "active_windows": active_windows,
            "reasons": reasons or ["Normal institutional liquidity conditions."],
            "upcoming_events": upcoming,
            "config": self.config.model_dump(mode="json"),
        }

    def export_state(self) -> dict[str, Any]:
        return {"config": self.config.model_dump(mode="json")}

    def import_state(self, state: dict[str, Any]) -> None:
        cfg = state.get("config")
        if isinstance(cfg, dict):
            self.update_config(cfg)
