import type { Metadata, Viewport } from "next";
import "../styles/globals.css";
import { AuthProvider } from "@/hooks/useAuth";
import { ToastProvider } from "@/components/common/ToastProvider";

export const viewport: Viewport = {
  themeColor: "#071426",
};

export const metadata: Metadata = {
  title: "CYRVANTA — Intelligence. Precision. Control.",
  description:
    "Institutional multi-asset algorithmic trading intelligence platform featuring CYRVANTA Radar, deterministic risk governance, multi-broker execution routing, and 112+ global instruments.",
  manifest: "/manifest.json",
  icons: {
    icon: [{ url: "/icon.svg", type: "image/svg+xml" }],
    apple: [{ url: "/apple-icon.svg", type: "image/svg+xml" }],
    shortcut: ["/icon.svg"],
  },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>
        <ToastProvider>
          <AuthProvider>{children}</AuthProvider>
        </ToastProvider>
      </body>
    </html>
  );
}
