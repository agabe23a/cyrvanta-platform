# CYRVANTA Cookie & Local Storage Policy

**Document Version**: `1.0.0` · **Effective Date**: Provisional Pre-Launch Draft (`2026-12-02`)
**Legal Review Notice**: *Subject to final ePrivacy / GDPR counsel verification prior to public commercial deployment.*

---

## 1. Purpose of Storage Technologies
CYRVANTA uses minimal browser storage strictly to maintain secure authentication, protect against unauthorized session abuse, and remember user interface preferences (such as timezone and reduced-motion accessibility settings).

## 2. Categories Used

| Storage Key / Type | Category | Purpose | Duration |
| :--- | :--- | :--- | :--- |
| `cyrvanta_access_token` | Strictly Necessary | Authenticates API requests for your active server-tracked session | Until sign-out, session revocation, or expiry |
| `cyrvanta_startup_seen` | Strictly Necessary (`sessionStorage`) | Prevents repeating the startup diagnostic overlay during intra-tab navigation | Current browser tab session |
| User Timezone / Chart Mode | Functional Preference | Preserves IANA timezone for Economic Calendar & Trading Sessions | Persistent until cleared |
| Advertising / Cross-Site Trackers | **NOT USED** | CYRVANTA does not embed advertising pixels or sell behavioral profiles | N/A |

## 3. Third-Party Embeds
When you view the **TradingView Live** chart mode, TradingView's embedded widget may apply its own functional preferences subject to TradingView's privacy/cookie policies. You may switch to **CYRVANTA Feed** mode at any time to view charts strictly from CYRVANTA's backend without loading external chart scripts.

## 4. Managing Your Preferences
You can revoke all active sessions immediately in **Settings → Account & Security**, sign out to clear local authentication tokens, or configure your browser to block non-essential storage.
