import { ClerkProvider } from "@clerk/nextjs";
import { clerkConfigured } from "@/lib/clerk-config";
import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "FinAgent Delta",
  description: "SEC financial statements, valuation scenarios, and historical risk for U.S. stocks.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{clerkConfigured() ? <ClerkProvider>{children}</ClerkProvider> : children}</body>
    </html>
  );
}
