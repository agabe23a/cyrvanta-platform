"""Innovative Feature #4B: Plain-English Custom Risk Guardrails Compiler & Deterministic Evaluator."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field

from shared.models.trading import MarketContext, Tick
from shared.utilities.time_utils import utc_now

_DAY_MAP = {
    "monday": 0,
    "tuesday": 1,
    "wednesday": 2,
    "thursday": 3,
    "friday": 4,
    "saturday": 5,
    "sunday": 6,
}


class CustomGuardrailRule(BaseModel):
    rule_id: str = Field(default_factory=lambda: f"grd-{uuid4().hex[:8]}")
    workspace_id: str
    raw_text: str
    rule_type: str  # "block_day_time" | "max_spread_pips" | "block_rsi_extreme" | "block_currency"
    target_currency_or_symbol: str | None = None
    day_of_week: int | None = None
    after_hour_utc: int | None = None
    threshold_value: float | None = None
    comparison: str | None = None  # "above" | "below"
    enabled: bool = True
    created_at: datetime = Field(default_factory=utc_now)


class CustomGuardrailCompiler:
    """Deterministically parses plain-English trader guardrails into structured enforceable rules."""

    def compile(self, workspace_id: str, text: str) -> CustomGuardrailRule:
        clean = text.strip()
        low = clean.lower()

        # Detect optional 6-char pair or 3-char currency mention
        sym_match = re.search(
            r"\b(EURUSD|GBPUSD|USDJPY|AUDUSD|USDCAD|USDCHF|NZDUSD|EURJPY|GBPJPY|EURGBP)\b",
            clean.upper(),
        )
        ccy_match = re.search(r"\b(USD|EUR|GBP|JPY|CHF|CAD|AUD|NZD|TRY|ZAR|MXN)\b", clean.upper())
        target = sym_match.group(1) if sym_match else (ccy_match.group(1) if ccy_match else None)

        # Pattern 1: Spread cap ("Max spread 1.8 pips on EURUSD")
        sp_match = re.search(r"spread\s*(?:<=|under|below|max|cap|of)?\s*(\d+(?:\.\d+)?)\s*pip", low)
        if not sp_match:
            sp_match = re.search(r"max\s+spread\s+(\d+(?:\.\d+)?)", low)
        if sp_match:
            return CustomGuardrailRule(
                workspace_id=workspace_id,
                raw_text=clean,
                rule_type="max_spread_pips",
                target_currency_or_symbol=target,
                threshold_value=float(sp_match.group(1)),
                comparison="above",
            )

        # Pattern 2: RSI extreme block ("Block trades when RSI above 75" / "below 25")
        rsi_match = re.search(r"rsi\s*(above|over|>|below|under|<)\s*(\d+(?:\.\d+)?)", low)
        if rsi_match:
            comp = "above" if rsi_match.group(1) in ("above", "over", ">") else "below"
            return CustomGuardrailRule(
                workspace_id=workspace_id,
                raw_text=clean,
                rule_type="block_rsi_extreme",
                target_currency_or_symbol=target,
                threshold_value=float(rsi_match.group(2)),
                comparison=comp,
            )

        # Pattern 3: Day/time blackout ("Never trade JPY pairs on Friday after 14:00 UTC")
        day_found: int | None = None
        for d_name, d_idx in _DAY_MAP.items():
            if d_name in low:
                day_found = d_idx
                break
        hour_match = re.search(r"(?:after|past|from)\s*(\d{1,2})(?::\d{2})?", low)
        if day_found is not None or hour_match is not None:
            return CustomGuardrailRule(
                workspace_id=workspace_id,
                raw_text=clean,
                rule_type="block_day_time",
                target_currency_or_symbol=target,
                day_of_week=day_found,
                after_hour_utc=int(hour_match.group(1)) if hour_match else 0,
            )

        # Pattern 4: Currency / symbol block ("Never trade TRY pairs" / "Block GBPJPY")
        if target and any(w in low for w in ("never", "block", "ban", "avoid", "no ")):
            return CustomGuardrailRule(
                workspace_id=workspace_id,
                raw_text=clean,
                rule_type="block_currency",
                target_currency_or_symbol=target,
            )

        raise ValueError(
            "Could not parse guardrail deterministically. Try formats like: "
            "'Never trade JPY pairs on Friday after 14:00 UTC', "
            "'Max spread 1.8 pips on EURUSD', 'Block trades when RSI above 75', or 'Avoid TRY pairs'."
        )


class CustomGuardrailEvaluator:
    """Evaluates compiled user guardrails before order submission (can ONLY tighten safety)."""

    def __init__(self) -> None:
        self._rules: dict[str, CustomGuardrailRule] = {}
        self.compiler = CustomGuardrailCompiler()

    def load_rules(self, rules: list[CustomGuardrailRule]) -> None:
        self._rules = {r.rule_id: r for r in rules}

    def add_from_text(self, workspace_id: str, raw_text: str) -> CustomGuardrailRule:
        rule = self.compiler.compile(workspace_id, raw_text)
        self._rules[rule.rule_id] = rule
        return rule

    def delete(self, rule_id: str) -> bool:
        return self._rules.pop(rule_id, None) is not None

    def list_rules(self, workspace_id: str) -> list[CustomGuardrailRule]:
        return [r for r in self._rules.values() if r.workspace_id == workspace_id]

    def evaluate(
        self,
        *,
        workspace_id: str,
        symbol: str,
        tick: Tick,
        context: MarketContext | None = None,
        now: datetime | None = None,
    ) -> list[str]:
        ref_now = now or utc_now()
        sym = symbol.upper().replace("/", "")
        violations: list[str] = []

        for rule in self._rules.values():
            if not rule.enabled or rule.workspace_id != workspace_id:
                continue
            if rule.target_currency_or_symbol and rule.target_currency_or_symbol not in sym:
                continue

            if rule.rule_type == "max_spread_pips" and rule.threshold_value is not None:
                if tick.spread_pips > rule.threshold_value:
                    violations.append(
                        f"Custom guardrail '{rule.raw_text}': spread {tick.spread_pips:.2f}p "
                        f"> {rule.threshold_value:.2f}p."
                    )
            elif (
                rule.rule_type == "block_rsi_extreme"
                and context is not None
                and rule.threshold_value is not None
            ):
                if rule.comparison == "above" and context.m15_rsi > rule.threshold_value:
                    violations.append(
                        f"Custom guardrail '{rule.raw_text}': M15 RSI {context.m15_rsi:.1f} "
                        f"> {rule.threshold_value:.1f}."
                    )
                elif rule.comparison == "below" and context.m15_rsi < rule.threshold_value:
                    violations.append(
                        f"Custom guardrail '{rule.raw_text}': M15 RSI {context.m15_rsi:.1f} "
                        f"< {rule.threshold_value:.1f}."
                    )
            elif rule.rule_type == "block_day_time":
                day_ok = rule.day_of_week is None or ref_now.weekday() == rule.day_of_week
                hr_ok = rule.after_hour_utc is None or ref_now.hour >= rule.after_hour_utc
                if day_ok and hr_ok:
                    violations.append(
                        f"Custom guardrail '{rule.raw_text}': active UTC schedule block "
                        f"({ref_now.strftime('%A %H:%M UTC')})."
                    )
            elif rule.rule_type == "block_currency":
                violations.append(f"Custom guardrail '{rule.raw_text}': {sym} is blocked by user rule.")

        return violations

    @staticmethod
    def serialize_rule(rule: CustomGuardrailRule) -> dict[str, Any]:
        return rule.model_dump(mode="json")
