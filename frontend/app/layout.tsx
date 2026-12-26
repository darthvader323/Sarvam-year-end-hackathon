import type { Metadata } from "next";
import { Instrument_Serif, Inter, Noto_Serif_Devanagari } from "next/font/google";
import "./globals.css";
import { Motion } from "@/components/motion-config";

const story = Instrument_Serif({ subsets: ["latin"], weight: "400", style: ["normal", "italic"], variable: "--font-story" });
const ui = Inter({ subsets: ["latin"], variable: "--font-ui" });
const deva = Noto_Serif_Devanagari({ subsets: ["devanagari"], weight: ["400", "500"], variable: "--font-deva" });

export const metadata: Metadata = {
  title: "The Last Human",
  description: "Preserve the voices, memories and stories of the people who matter most.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" data-theme="light" className={`${story.variable} ${ui.variable} ${deva.variable}`}>
      <body className="min-h-screen antialiased">
        <Motion>{children}</Motion>
      </body>
    </html>
  );
}
