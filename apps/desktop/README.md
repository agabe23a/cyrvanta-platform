# CYRVANTA Desktop Client Architecture (Tauri v2 Target)

The CYRVANTA Web Application (`apps/web/`) ships as an installable Progressive Web App (`public/manifest.json`) with desktop notifications and offline-safe motion preferences.

For native OS packaging (Windows `.msi`, macOS `.dmg`, Linux `.AppImage`), this workspace directory is reserved for a lightweight **Tauri v2** shell wrapping the compiled Next.js application (`apps/web`) alongside an optional bundled local MetaTrader 5 Bridge supervisor (`scripts/mt5_windows_connector.ps1` on Windows).

## Design Principles
- **Zero Business Logic Duplication**: All quantitative strategies, risk governance, broker routing, and audit trails execute exclusively in the CYRVANTA FastAPI backend (`backend/` + `trading/`).
- **OS Keychain Security**: Native packaging stores session tokens in the OS credential store rather than browser storage.
- **Native System Tray & A+ Alerts**: Connects directly to `/api/v1/ws/{workspace_id}` for low-latency multi-symbol quotes and Grade `A+` desktop notifications.
