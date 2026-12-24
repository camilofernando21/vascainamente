import type { Metadata, Viewport } from "next";
import { Instrument_Serif, DM_Mono } from "next/font/google";
import "./globals.css";
import GrainCanvas from "@/components/effects/GrainCanvas";
import CustomCursor from "@/components/effects/CustomCursor";
import ConsentManager from "@/components/consent/ConsentManager";
import InstallPrompt from "@/components/pwa/InstallPrompt";
import { OG_DEFAULTS, SITE_DESCRIPTION, SITE_URL } from "@/lib/site";

const instrumentSerif = Instrument_Serif({
  subsets: ["latin"],
  weight: "400",
  style: ["normal", "italic"],
  variable: "--font-serif",
  display: "swap",
});

const dmMono = DM_Mono({
  subsets: ["latin"],
  weight: ["300", "400", "500"],
  variable: "--font-mono",
  display: "swap",
});

export const metadata: Metadata = {
  metadataBase: new URL(SITE_URL),
  title: {
    default: "Vascainamente · Notícias do Vasco da Gama",
    template: "%s · Vascainamente",
  },
  description: SITE_DESCRIPTION,
  openGraph: { ...OG_DEFAULTS, type: "website" },
  twitter: { card: "summary_large_image" },
  appleWebApp: { capable: true, title: "Vascainamente", statusBarStyle: "black" },
  // Next 15 only writes the new name of this tag; older iPhones still read this one
  other: { "apple-mobile-web-app-capable": "yes" },
};

export const viewport: Viewport = {
  themeColor: "#0D0D0D",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="pt-BR" suppressHydrationWarning className={`${instrumentSerif.variable} ${dmMono.variable}`}>
      <body className="antialiased">
        {children}
        <GrainCanvas />
        <CustomCursor />
        <ConsentManager />
        <InstallPrompt />
      </body>
    </html>
  );
}
