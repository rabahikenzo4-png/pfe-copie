import "@fontsource/montserrat/400.css";
import "@fontsource/montserrat/500.css";
import "@fontsource/montserrat/600.css";
import "@fontsource/montserrat/700.css";
import "@fontsource/montserrat/800.css";
import "./globals.css";
import type { Metadata } from "next";
import Fournisseurs from "@/components/Fournisseurs";

export const metadata: Metadata = { title: "Copilot Business Sécurisé — Société Générale Algérie" };

export default function Racine({ children }: { children: React.ReactNode }) {
  return (
    <html lang="fr">
      <body><Fournisseurs>{children}</Fournisseurs></body>
    </html>
  );
}
