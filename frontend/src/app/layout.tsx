import type { Metadata, Viewport } from "next";

import { Providers } from "@/components/shell/providers";
import "leaflet/dist/leaflet.css";
import "./globals.css";

export const metadata: Metadata = {
  title: { default: "SURAG — Satellite intelligence", template: "%s · SURAG" },
  description: "Search satellite imagery in plain language, define an area, detect change and review the evidence.",
};

export const viewport: Viewport = {
  themeColor: "#0A1115",
  colorScheme: "dark",
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-dvh">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
