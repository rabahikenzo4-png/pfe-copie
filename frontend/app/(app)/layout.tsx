"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import Copilot from "@/components/Copilot";
import { Icone } from "@/components/Icones";
import { api } from "@/lib/api";
import type { MesAcces, Moi } from "@/lib/types";

const PAGES = [
  { href: "/", libelle: "Accueil", icone: "accueil" },
  { href: "/mes-acces", libelle: "Mes accès", icone: "cadenas" },
  { href: "/mes-questions", libelle: "Mes questions", icone: "horloge" },
] as const;

// pages propres à une famille, affichées dans le menu après l'accueil
const PAGES_DIR = [
  { href: "/tableau-de-bord", libelle: "Tableau de bord", icone: "graphique" },
  { href: "/carte", libelle: "Carte par wilaya", icone: "carte" },
] as const;
const PAGES_MKT = [
  { href: "/segments", libelle: "Segments", icone: "graphique" },
  { href: "/retention", libelle: "Rétention", icone: "bouclier" },
  { href: "/campagnes", libelle: "Campagnes", icone: "horloge" },
] as const;
const PAGES_PRD = [{ href: "/produit", libelle: "Mon produit", icone: "graphique" }] as const;
const PAGES_DAT = [{ href: "/etudes", libelle: "Études", icone: "graphique" }] as const;
const PAGES_AUD = [
  { href: "/audit/journal", libelle: "Journal", icone: "horloge" },
  { href: "/audit/refus", libelle: "Refus et alertes", icone: "bouclier" },
  { href: "/audit/comptes", libelle: "Comptes", icone: "cadenas" },
  { href: "/audit/revue", libelle: "Revue des accès", icone: "accueil" },
  { href: "/audit/exports", libelle: "Exports de ciblage", icone: "cadenas" },
  { href: "/audit/front", libelle: "Front de Pareto", icone: "graphique" },
] as const;

const MOTEUR = { local: "Local", remote: "Distant", mock: "Simulateur" } as const;

export default function Gabarit({ children }: { children: React.ReactNode }) {
  const chemin = usePathname();
  // fenêtre étroite : le Copilot est un tiroir, fermé au départ pour ne pas couvrir la page
  const [copilot, setCopilot] = useState(() => typeof window === "undefined" || window.innerWidth > 1100);
  const moi = useQuery({ queryKey: ["moi"], queryFn: () => api<Moi>("/api/moi") });
  const acces = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  const llm = useQuery({ queryKey: ["llm"], refetchInterval: 60_000, queryFn: () => api<{ mode: keyof typeof MOTEUR; disponible: boolean }>("/api/etat-llm") });

  async function deconnecter() {
    await api("/auth/deconnexion", {}).catch(() => undefined);
    window.location.assign("/connexion");
  }

  if (moi.isError || acces.isError)
    return <div className="page-content" role="alert"><p>Le service est indisponible. Rechargez la page dans un instant.</p></div>;
  if (!moi.data || !acces.data) return <div className="page-content">Chargement…</div>;
  const m = moi.data, a = acces.data;
  const propres = { DIR: PAGES_DIR, MKT: PAGES_MKT, PRD: PAGES_PRD, DAT: PAGES_DAT, AUD: PAGES_AUD }[a.famille];
  const pages = [PAGES[0], ...propres, ...PAGES.slice(1)];
  const page = pages.find((p) => p.href === chemin)?.libelle ?? "";

  return (
    <div className={`app-shell${copilot ? "" : " copilot-closed"}`} style={{ ["--demo-bar-h" as string]: "0px" }}>
      <aside className="nav-rail" aria-label="Navigation principale">
        <div className="nav-brand">
          <div className="sga-logo">
            <span className="sga-mark" aria-hidden="true"><span className="sga-mark-bar" /></span>
            <div className="sga-wordmark">
              <span className="sga-wordmark-brand">Société Générale Algérie</span>
              <span className="sga-wordmark-sub">Copilot Business Sécurisé</span>
            </div>
          </div>
        </div>
        <nav className="nav-scroll">
          <div className="nav-section-title">{a.famille_libelle}</div>
          {pages.map((p) => (
            <Link key={p.href} href={p.href} className={`nav-item${chemin === p.href ? " active" : ""}`} aria-current={chemin === p.href ? "page" : undefined}>
              <Icone nom={p.icone} /><span>{p.libelle}</span>
            </Link>
          ))}
        </nav>
        <div className="nav-footer">
          <div className="user-chip">
            <div className="user-avatar">{m.prenom[0]}{m.nom[0]}</div>
            <div className="user-meta"><strong>{m.prenom} {m.nom}</strong><span>{a.poste_libelle}</span></div>
          </div>
          <button type="button" className="btn btn-secondary btn-xs" onClick={deconnecter}>Déconnexion</button>
        </div>
      </aside>

      <div className="main-column">
        <header className="topbar">
          <div className="topbar-title-group">
            <div className="breadcrumb">{a.famille_libelle} · Siège</div>
            <h1 className="topbar-title">{page}</h1>
          </div>
          <div className="topbar-actions">
            {llm.data && <span className="engine-pill">{llm.data.disponible && <span className="engine-dot" />}Moteur : {llm.data.disponible ? MOTEUR[llm.data.mode] : "indisponible"}</span>}
            <button type="button" className="btn btn-secondary btn-sm" aria-expanded={copilot} onClick={() => setCopilot(!copilot)}>
              <Icone nom="bulle" />Copilot
            </button>
          </div>
        </header>
        <main className="page-content">{children}</main>
      </div>

      <Copilot acces={a} page={page} indisponible={llm.data?.disponible === false} />
    </div>
  );
}
