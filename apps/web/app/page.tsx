/**
 * Minimal technical scaffold entry page.
 * Full dashboard, mobile home, trade, portfolio, strategies, risk centre, and analytics screens
 * are intentionally deferred until Product Owner approval of docs/design/screen-specifications.md.
 */

export default function HomeScaffoldPage() {
  return (
    <main style={{ maxWidth: 720, margin: "48px auto", padding: "0 24px", lineHeight: 1.6 }}>
      <p style={{ color: "var(--cy-accent-cyan)", fontWeight: 600, letterSpacing: "0.12em" }}>
        CYRVANTA · DEMO ENVIRONMENT SCAFFOLD
      </p>
      <h1 style={{ fontFamily: "var(--cy-font-display)", margin: "8px 0" }}>
        INTELLIGENCE. PRECISION. CONTROL.
      </h1>
      <p style={{ color: "var(--cy-text-secondary)" }}>
        Technical frontend scaffolding is initialized. Full screen-by-screen UI implementation will
        proceed once the Product Owner approves{" "}
        <code>docs/design/screen-specifications.md</code>.
      </p>
    </main>
  );
}
