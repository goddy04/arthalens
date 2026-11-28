import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "ArthaLens — Personal Wealth Management (India)",
  description:
    "Transparent, deterministic-first personal wealth planning, mutual fund intelligence, and portfolio tracking for Indian investors.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen antialiased">{children}</body>
    </html>
  );
}
