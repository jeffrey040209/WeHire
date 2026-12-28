import { Suspense } from "react";
import type { Metadata, Viewport } from "next";
import { Geist_Mono, Instrument_Sans } from "next/font/google";
import { AssistantWidget } from "@/components/assistant/assistant-widget";
import { MotionProvider, SpotlightTracker } from "@/components/ui/motion";
import { ThemeWatcher } from "@/components/ui/theme-toggle";
import { sidebarScript } from "@/lib/sidebar";
import { themeScript } from "@/lib/theme";
import "./globals.css";

const instrumentSans = Instrument_Sans({
  variable: "--font-instrument-sans",
  subsets: ["latin"],
});

const geistMono = Geist_Mono({
  variable: "--font-geist-mono",
  subsets: ["latin"],
});

export const metadata: Metadata = {
  title: { default: "WeHire | Staff Workspace", template: "%s | WeHire" },
  description: "WeHire staff sign-in and assigned recruitment workspace",
};

export const viewport: Viewport = {
  // The default theme is light regardless of the OS colour scheme (see lib/theme.ts).
  themeColor: "#f6f2f4",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    // data-mode (and data-sidebar) are set by the head scripts before first paint, hence suppressHydrationWarning.
    <html
      lang="en"
      data-mode="light"
      suppressHydrationWarning
      className={`${instrumentSans.variable} ${geistMono.variable} h-full antialiased`}
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeScript }} />
        <script dangerouslySetInnerHTML={{ __html: sidebarScript }} />
      </head>
      <body className="flex min-h-full flex-col">
        <div aria-hidden className="ambient"><span className="orb orb-1" /><span className="orb orb-2" /><span className="orb orb-3" /><span className="orb orb-4" /></div>
        <ThemeWatcher />
        <SpotlightTracker />
        <MotionProvider>
          {children}
          {/* Private staff assistant persists across navigation. */}
          <Suspense fallback={null}><AssistantWidget /></Suspense>
        </MotionProvider>
      </body>
    </html>
  );
}
