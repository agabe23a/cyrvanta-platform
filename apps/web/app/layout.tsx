import type { Metadata } from "next";
import "../styles/globals.css";
import { AuthProvider } from "@/hooks/useAuth";

export const metadata: Metadata = {
  title: "CYRVANTA — Intelligence. Precision. Control.",
  description:
    "Adaptive multi-market algorithmic trading intelligence platform featuring CYRVANTA Radar, deterministic risk engineering, and complete Forex coverage.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
