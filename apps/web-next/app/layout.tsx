import type { Metadata } from "next";
import type { ReactNode } from "react";
import "./globals.css";
import "./tailwind.css";
import { DonnaQueryProvider } from "@/lib/query";

export const metadata: Metadata = {
  title: "Donna",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>
        <DonnaQueryProvider>{children}</DonnaQueryProvider>
      </body>
    </html>
  );
}
