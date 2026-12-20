"use client";
import { useEffect, useRef } from "react";

interface Etat { enCours: boolean; erreur?: string; masques?: number }

export function Bloc({ titre, sousTitre, etat, children }: { titre: string; sousTitre?: string; etat: Etat; children: React.ReactNode }) {
  return (
    <section className="card">
      <div className="card-header"><div><h3>{titre}</h3>{sousTitre && <p>{sousTitre}</p>}</div></div>
      <div className="card-body">
        {etat.erreur ? <p role="alert">{etat.erreur}</p> : etat.enCours ? <p aria-busy="true">Chargement…</p> : children}
        {!!etat.masques && <p className="msg-footer-meta">{etat.masques} groupe(s) trop petit(s) masqué(s)</p>}
      </div>
    </section>
  );
}

/** `option` doit être stable (useMemo) : sinon le graphique est recréé à chaque rendu. */
export function Graphe({ option, hauteur = 260, description }: { option: object; hauteur?: number; description: string }) {
  const zone = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let annule = false, nettoyer = () => {};
    import("echarts").then((echarts) => {
      if (annule || !zone.current) return;
      const g = echarts.init(zone.current, undefined, { renderer: "svg" }); // net à l'impression
      g.setOption({ animation: false, color: ["#245766", "#E9041E"], grid: { containLabel: true, left: 4, right: 12, top: 30, bottom: 4 }, tooltip: { trigger: "axis" }, ...option });
      const observateur = new ResizeObserver(() => g.resize());
      observateur.observe(zone.current);
      nettoyer = () => { observateur.disconnect(); g.dispose(); };
    });
    return () => { annule = true; nettoyer(); };
  }, [option]);
  return <div ref={zone} role="img" aria-label={description} style={{ height: hauteur }} />;
}

const NOMS = { DIR: "Direction et Pilotage", MKT: "Marketing et Fidélisation", PRD: "Produits et Digital", DAT: "Études et Data", AUD: "Conformité et Audit" } as const;

/** Les pages d'une famille ne s'affichent que pour elle ; les droits sur les données restent à l'API. */
export function Reserve({ attendue, famille, children }: { attendue: keyof typeof NOMS; famille?: string; children: React.ReactNode }) {
  if (!famille) return <p>Chargement…</p>;
  if (famille !== attendue) return <p role="alert">Cette page est réservée à la famille {NOMS[attendue]}.</p>;
  return <>{children}</>;
}

export function Fenetre({ titre, fermer, pied, children }: { titre: string; fermer: () => void; pied: React.ReactNode; children: React.ReactNode }) {
  useEffect(() => {
    const echap = (e: KeyboardEvent) => e.key === "Escape" && fermer();
    window.addEventListener("keydown", echap);
    return () => window.removeEventListener("keydown", echap);
  }, [fermer]);
  return (
    <div role="dialog" aria-modal="true" aria-label={titre} className="modal-backdrop" style={{ position: "fixed", inset: 0, zIndex: 200 }} onClick={(e) => e.target === e.currentTarget && fermer()}>
      <div className="modal-card">
        <div className="modal-head"><h3>{titre}</h3></div>
        <div className="modal-body">{children}</div>
        <div className="modal-foot">{pied}</div>
      </div>
    </div>
  );
}
