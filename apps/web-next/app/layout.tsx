import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import "./tailwind.css";

export const metadata: Metadata = {
  title: "Donna",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
