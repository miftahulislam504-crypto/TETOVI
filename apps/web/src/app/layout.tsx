import type { Metadata } from "next";
import { Hind_Siliguri, Noto_Serif_Bengali } from "next/font/google";
import { SiteHeader } from "@/components/site-header";
import { StopCodespace } from "@/components/stop-codespace";
import { SystemCheck } from "@/components/system-check";
import "./globals.css";

// Both families cover Bengali and Latin, so mixed-script text renders consistently.
const ui = Hind_Siliguri({
  subsets: ["bengali", "latin"],
  weight: ["400", "500", "600"],
  variable: "--font-ui",
  display: "swap",
});

const read = Noto_Serif_Bengali({
  subsets: ["bengali", "latin"],
  weight: ["400", "600"],
  variable: "--font-read",
  display: "swap",
});

export const metadata: Metadata = {
  title: "Story to Video",
  description: "Turn a Bengali or English story into a narrated 2D video.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${ui.variable} ${read.variable}`}>
      <body className="font-sans">
        <SiteHeader />
        <SystemCheck />
        <StopCodespace />
        <main className="mx-auto max-w-4xl px-6 py-12">{children}</main>
      </body>
    </html>
  );
}
