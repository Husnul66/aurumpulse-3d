import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Aurumpulse 3D — Finansal İstihbarat",
  description:
    "Finans piyasaları ve fiyat eşiği bildirimleri için etkileşimli 3D vitrin.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="tr">
      <body>{children}</body>
    </html>
  );
}
