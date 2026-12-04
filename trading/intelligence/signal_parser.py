"""Tap-to-Trade Free-Text Signal Parser, Symbol Alias Resolver & Shareable Signal Link Builder.

Parses signals such as:
  - "BUY GOLD 2350 SL 2340 TP 2370"
  - "SELL EUR/USD @ 1.0880 SL 1.0910 TP 1.0820"
  - "LONG NAS100 21150 SL 21080 TP 21320"
  - "SHORT GU 1.2720 SL 1.2755 TP 1.2640"
Resolves retail/institutional aliases to canonical CYRVANTA symbols and encodes/decodes
shareable URL-safe Tap-to-Trade links (`/trade?tap=...`).
"""

from __future__ import annotations

import base64
import json
import re
from typing import Any

from pydantic import BaseModel, Field

from shared.constants.markets import INSTRUMENT_REGISTRY, OrderSide, get_instrument_spec

SYMBOL_ALIAS_MAP: dict[str, str] = {
    # Precious Metals & Commodities
    "GOLD": "XAUUSD",
    "XAU": "XAUUSD",
    "XAU/USD": "XAUUSD",
    "SILVER": "XAGUSD",
    "XAG": "XAGUSD",
    "OIL": "USOIL",
    "WTI": "USOIL",
    "CRUDE": "USOIL",
    "BRENT": "UKOIL",
    "NATGAS": "NGAS",
    # Global Indices
    "NAS": "US100",
    "NAS100": "US100",
    "NASDAQ": "US100",
    "USTEC": "US100",
    "NDX": "US100",
    "SPX": "US500",
    "SP500": "US500",
    "SPY": "US500",
    "DOW": "US30",
    "DJ30": "US30",
    "WS30": "US30",
    "DAX": "DE40",
    "GER40": "DE40",
    "GER30": "DE40",
    "FTSE": "UK100",
    "NIKKEI": "JP225",
    "HSI": "HK50",
    "ASX200": "AU200",
    # Digital Assets
    "BTC": "BTCUSD",
    "BITCOIN": "BTCUSD",
    "ETH": "ETHUSD",
    "ETHEREUM": "ETHUSD",
    "SOL": "SOLUSD",
    "SOLANA": "SOLUSD",
    "XRP": "XRPUSD",
    "DOGE": "DOGEUSD",
    # FX Nicknames & Shorthands
    "EU": "EURUSD",
    "FIBER": "EURUSD",
    "GU": "GBPUSD",
    "CABLE": "GBPUSD",
    "UJ": "USDJPY",
    "GJ": "GBPJPY",
    "GUPPY": "GBPJPY",
    "EJ": "EURJPY",
    "AU": "AUDUSD",
    "AUSSIE": "AUDUSD",
    "NU": "NZDUSD",
    "KIWI": "NZDUSD",
    "UCAD": "USDCAD",
    "LOONIE": "USDCAD",
    "UCHF": "USDCHF",
    "SWISSY": "USDCHF",
}


class ParsedTapSignal(BaseModel):
    raw_text: str = ""
    raw_symbol_token: str
    resolved_symbol: str
    alias_applied: bool = False
    side: OrderSide
    entry_price: float | None = None
    stop_loss: float
    take_profit: float
    risk_reward_ratio: float
    stop_loss_pips: float
    note: str = ""
    warnings: list[str] = Field(default_factory=list)
    encoded_token: str = ""


def resolve_symbol_alias(token: str) -> tuple[str, bool]:
    """Resolve an alias (e.g. GOLD, NAS100, GU, EUR/USD) to a canonical CYRVANTA symbol."""
    cleaned = token.strip().upper().replace("FX:", "").replace("OANDA:", "")
    if cleaned in SYMBOL_ALIAS_MAP:
        return SYMBOL_ALIAS_MAP[cleaned], True
    compact = cleaned.replace("/", "").replace("_", "").replace("-", "")
    if compact in SYMBOL_ALIAS_MAP:
        return SYMBOL_ALIAS_MAP[compact], True
    if compact in INSTRUMENT_REGISTRY:
        return compact, compact != cleaned
    # Validate via get_instrument_spec (supports dynamic 6-char ISO FX crosses too)
    spec = get_instrument_spec(compact)
    return spec.symbol, spec.symbol != cleaned


def encode_signal_payload(
    *,
    symbol: str,
    side: OrderSide,
    stop_loss: float,
    take_profit: float,
    entry_price: float | None = None,
    note: str = "",
) -> str:
    """Encode a structured signal into a compact URL-safe token for `/trade?tap=...` links."""
    payload: dict[str, Any] = {
        "s": symbol.upper().replace("/", ""),
        "d": side.value,
        "sl": stop_loss,
        "tp": take_profit,
    }
    if entry_price is not None:
        payload["e"] = entry_price
    if note.strip():
        payload["n"] = note.strip()[:140]
    raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def decode_signal_payload(encoded_token: str) -> ParsedTapSignal:
    """Decode a URL-safe Tap-to-Trade token back into a validated ParsedTapSignal."""
    tok = encoded_token.strip()
    if "tap=" in tok:
        tok = tok.split("tap=", 1)[1].split("&", 1)[0]
    pad = "=" * ((4 - len(tok) % 4) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(tok + pad).decode("utf-8"))
    except Exception as exc:
        raise ValueError("Invalid or corrupted Tap-to-Trade signal link.") from exc

    raw_sym = str(data.get("s") or "")
    resolved, alias_applied = resolve_symbol_alias(raw_sym)
    side_str = str(data.get("d") or "").lower()
    if side_str not in ("buy", "sell"):
        raise ValueError("Encoded signal missing valid buy/sell direction.")
    side = OrderSide(side_str)
    sl = float(data["sl"])
    tp = float(data["tp"])
    entry = float(data["e"]) if data.get("e") is not None else None
    note = str(data.get("n") or "")

    return _build_validated_signal(
        raw_text=f"{side.value.upper()} {resolved} {entry or 'MKT'} SL {sl} TP {tp}",
        raw_symbol_token=raw_sym,
        resolved_symbol=resolved,
        alias_applied=alias_applied,
        side=side,
        entry_price=entry,
        stop_loss=sl,
        take_profit=tp,
        note=note,
    )


def _build_validated_signal(
    *,
    raw_text: str,
    raw_symbol_token: str,
    resolved_symbol: str,
    alias_applied: bool,
    side: OrderSide,
    entry_price: float | None,
    stop_loss: float,
    take_profit: float,
    note: str = "",
) -> ParsedTapSignal:
    spec = get_instrument_spec(resolved_symbol)
    ref_entry = entry_price if entry_price is not None else spec.reference_price

    if stop_loss <= 0 or take_profit <= 0 or ref_entry <= 0:
        raise ValueError("Entry, Stop Loss, and Take Profit must be positive prices.")

    if side == OrderSide.BUY:
        if stop_loss >= ref_entry:
            raise ValueError(f"BUY Stop Loss ({stop_loss}) must be strictly below entry ({ref_entry}).")
        if take_profit <= ref_entry:
            raise ValueError(f"BUY Take Profit ({take_profit}) must be strictly above entry ({ref_entry}).")
    else:
        if stop_loss <= ref_entry:
            raise ValueError(f"SELL Stop Loss ({stop_loss}) must be strictly above entry ({ref_entry}).")
        if take_profit >= ref_entry:
            raise ValueError(f"SELL Take Profit ({take_profit}) must be strictly below entry ({ref_entry}).")

    sl_dist = abs(ref_entry - stop_loss)
    tp_dist = abs(take_profit - ref_entry)
    sl_pips = round(sl_dist / max(spec.pip_size, 1e-9), 2)
    rr = round(tp_dist / sl_dist, 2) if sl_dist > 0 else 0.0

    warnings: list[str] = []
    if rr < 1.5:
        warnings.append(
            f"Reward:Risk is {rr:.2f}R (below default 1.50R minimum — Risk Engine may reject)."
        )
    if sl_pips < 4.0:
        warnings.append(
            f"Very tight Stop Loss ({sl_pips:.1f} pips) increases stop-out sensitivity to spread/slippage."
        )

    encoded = encode_signal_payload(
        symbol=resolved_symbol,
        side=side,
        stop_loss=round(stop_loss, spec.digits),
        take_profit=round(take_profit, spec.digits),
        entry_price=round(entry_price, spec.digits) if entry_price is not None else None,
        note=note,
    )
    return ParsedTapSignal(
        raw_text=raw_text,
        raw_symbol_token=raw_symbol_token,
        resolved_symbol=resolved_symbol,
        alias_applied=alias_applied,
        side=side,
        entry_price=round(entry_price, spec.digits) if entry_price is not None else None,
        stop_loss=round(stop_loss, spec.digits),
        take_profit=round(take_profit, spec.digits),
        risk_reward_ratio=rr,
        stop_loss_pips=sl_pips,
        note=note,
        warnings=warnings,
        encoded_token=encoded,
    )


_DIR_RE = re.compile(r"\b(BUY|SELL|LONG|SHORT)\b", re.IGNORECASE)
_SL_RE = re.compile(r"\b(?:SL|STOP(?:\s*LOSS)?)\s*[:=@]?\s*(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_TP_RE = re.compile(r"\b(?:TP1?|TAKE\s*PROFIT|TARGET)\s*[:=@]?\s*(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_ENTRY_RE = re.compile(r"(?:@|ENTRY|AT)\s*[:=]?\s*(\d+(?:\.\d+)?)", re.IGNORECASE)


def parse_tap_signal(text_or_link: str, *, fallback_market_price: float | None = None) -> ParsedTapSignal:
    """Parse either an encoded Tap-to-Trade URL/token or natural free-text signal string."""
    raw = text_or_link.strip()
    if not raw:
        raise ValueError("Signal text or encoded link cannot be empty.")

    # Auto-detect encoded shareable link or Base64 token
    if "tap=" in raw or (len(raw) >= 16 and " " not in raw and re.fullmatch(r"[A-Za-z0-9_-]+=*", raw)):
        return decode_signal_payload(raw)

    dir_m = _DIR_RE.search(raw)
    if not dir_m:
        raise ValueError("Could not detect direction (BUY / SELL / LONG / SHORT) in signal text.")
    raw_dir = dir_m.group(1).upper()
    side = OrderSide.BUY if raw_dir in ("BUY", "LONG") else OrderSide.SELL

    sl_m = _SL_RE.search(raw)
    tp_m = _TP_RE.search(raw)
    if not sl_m or not tp_m:
        raise ValueError("Signal must include both Stop Loss (SL <price>) and Take Profit (TP <price>).")
    sl = float(sl_m.group(1))
    tp = float(tp_m.group(1))

    # Extract symbol token immediately following direction (or first valid alias/symbol token)
    after_dir = raw[dir_m.end() :].strip()
    tokens = re.findall(r"[A-Za-z][A-Za-z0-9/_-]{1,12}", after_dir)
    if not tokens:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9/_-]{1,12}", raw)

    resolved_sym: str | None = None
    raw_sym_tok = ""
    alias_applied = False
    skip_words = {
        "BUY",
        "SELL",
        "LONG",
        "SHORT",
        "SL",
        "TP",
        "TP1",
        "AT",
        "ENTRY",
        "STOP",
        "LOSS",
        "NOW",
        "MARKET",
    }
    for tok in tokens:
        if tok.upper() in skip_words:
            continue
        try:
            resolved_sym, alias_applied = resolve_symbol_alias(tok)
            raw_sym_tok = tok.upper()
            break
        except KeyError:
            continue

    if resolved_sym is None:
        raise ValueError(
            "Could not recognize a supported instrument or alias (e.g. GOLD, EURUSD, NAS100, BTC)."
        )

    # Detect explicit entry price (either `@ 2350` or numeric token right after symbol before SL/TP)
    entry_px: float | None = None
    entry_m = _ENTRY_RE.search(raw)
    if entry_m:
        entry_px = float(entry_m.group(1))
    else:
        # Look for a standalone number between symbol and SL/TP
        sl_start = sl_m.start()
        prefix_chunk = raw[dir_m.end() : sl_start]
        sym_pos = prefix_chunk.upper().find(raw_sym_tok)
        search_chunk = prefix_chunk[sym_pos + len(raw_sym_tok) :] if sym_pos >= 0 else prefix_chunk
        num_m = re.search(r"\b(\d+(?:\.\d+)?)\b", search_chunk)
        if num_m:
            entry_px = float(num_m.group(1))

    if entry_px is None and fallback_market_price is not None:
        entry_px = fallback_market_price

    return _build_validated_signal(
        raw_text=raw,
        raw_symbol_token=raw_sym_tok,
        resolved_symbol=resolved_sym,
        alias_applied=alias_applied,
        side=side,
        entry_price=entry_px,
        stop_loss=sl,
        take_profit=tp,
    )
