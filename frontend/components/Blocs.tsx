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

/** Les pages Direction ne s'affichent que pour DIR ; les droits sur les données restent à l'API. */
export function ReserveDirection({ famille, children }: { famille?: string; children: React.ReactNode }) {
  if (!famille) return <p>Chargement…</p>;
  if (famille !== "DIR") return <p role="alert">Cette page est réservée à la famille Direction et Pilotage.</p>;
  return <>{children}</>;
}
