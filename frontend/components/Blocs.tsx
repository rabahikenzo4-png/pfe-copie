"use client";
import { useEffect, useLayoutEffect, useRef } from "react";

interface Etat { enCours: boolean; erreur?: string; masques?: number; vide?: boolean }

export const AUCUN_RESULTAT = "Aucun résultat à afficher pour cette demande.";

export function Bloc({ titre, sousTitre, etat, children }: { titre: string; sousTitre?: string; etat: Etat; children: React.ReactNode }) {
  return (
    <section className="card">
      <div className="card-header"><div><h3>{titre}</h3>{sousTitre && <p>{sousTitre}</p>}</div></div>
      <div className="card-body">
        {etat.erreur ? <p role="alert">{etat.erreur}</p> : etat.enCours ? <p aria-busy="true">Chargement…</p> : etat.vide ? <p>{AUCUN_RESULTAT}</p> : children}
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

/** <dialog> natif : le focus reste dans la fenêtre, Échap la ferme, puis le focus revient au bouton d'origine. */
export function Fenetre({ titre, fermer, pied, children }: { titre: string; fermer: () => void; pied: React.ReactNode; children: React.ReactNode }) {
  const fenetre = useRef<HTMLDialogElement>(null);
  // "layout" : fermer avant que React retire la fenêtre, sinon le focus est perdu
  useLayoutEffect(() => {
    const d = fenetre.current!;
    d.showModal();
    return () => d.close();
  }, []);
  return (
    <dialog ref={fenetre} aria-label={titre} className="modal-backdrop" onCancel={(e) => { e.preventDefault(); fermer(); }} onClick={(e) => e.target === e.currentTarget && fermer()}>
      <div className="modal-card">
        <div className="modal-head"><h3>{titre}</h3></div>
        <div className="modal-body">{children}</div>
        <div className="modal-foot">{pied}</div>
      </div>
    </dialog>
  );
}
