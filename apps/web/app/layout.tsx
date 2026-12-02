import type { Metadata } from "next";
import "../styles/tokens.css";

export const metadata: Metadata = {
  title: "CYRVANTA — Intelligence. Precision. Control.",
  description: "Adaptive multi-market algorithmic trading intelligence platform (DEMO scaffold).",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body
        style={{
          margin: 0,
          backgroundColor: "var(--cy-bg-primary)",
          color: "var(--cy-text-primary)",
          fontFamily: "var(--cy-font-sans)",
        }}
      >
        {children}
      </body>
    </html>
  );
}
