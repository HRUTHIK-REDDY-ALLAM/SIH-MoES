import { Noto_Sans, Noto_Sans_Devanagari, Noto_Sans_Telugu } from "next/font/google";
import Footer from "./components/Footer";
import Header from "./components/Header";
import Offline from "./components/Offline";
import "./globals.css";

const latin = Noto_Sans({ subsets: ["latin"], variable: "--latin", display: "swap" });
const telugu = Noto_Sans_Telugu({ subsets: ["telugu"], variable: "--telugu", display: "swap", preload: false });
const devanagari = Noto_Sans_Devanagari({ subsets: ["devanagari"], variable: "--devanagari", display: "swap", preload: false });

const url = process.env.NEXT_PUBLIC_SITE_URL || "http://localhost:8000";

export const metadata = {
  metadataBase: new URL(url),
  title: { default: "Varsha: monsoon outlook for every village of Telangana", template: "%s | Varsha" },
  description:
    "Chances of monsoon arrival, dry spells and heavy rain for the next four weeks, and crop advice in Telugu, Hindi and English, for 588 mandals and 12,769 villages. Built by Team Utkarsh for SIH 2026.",
  authors: [{ name: "Team Utkarsh, winners of Smart India Hackathon 2025" }],
  openGraph: { title: "Varsha", description: "Monsoon outlook and crop advice for every village of Telangana.", type: "website", locale: "en_IN" },
};

export const viewport = { themeColor: "#162f6a" };

export default function RootLayout({ children }) {
  return (
    <html lang="en" className={`${latin.variable} ${telugu.variable} ${devanagari.variable}`} suppressHydrationWarning>
      <body style={{ "--sans": "var(--latin), var(--telugu), var(--devanagari)" }}>
        <Header />
        <main id="main" tabIndex={-1}>
          {children}
        </main>
        <Footer />
        <Offline />
      </body>
    </html>
  );
}
