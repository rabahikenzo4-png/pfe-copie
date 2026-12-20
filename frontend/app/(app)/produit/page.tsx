"use client";
import { useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Bloc, Graphe, Reserve } from "@/components/Blocs";
import { api } from "@/lib/api";
import { formater, PRODUITS } from "@/lib/libelles";
import { Ligne, useRequete } from "@/lib/requetes";
import type { MesAcces } from "@/lib/types";

const SEUIL = 0.7;
const TRANCHES = [0, 0.2, 0.4, 0.6, 0.8];
const nomProduit = (p: string) => PRODUITS[p] ?? p;

export default function MonProduit() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  return <Reserve attendue="PRD" famille={a?.famille}>{a?.produit && <Contenu acces={a} produit={a.produit} />}</Reserve>;
}

function Contenu({ acces, produit }: { acces: MesAcces; produit: string }) {
  const visibles = (nom: string) => acces.indicateurs.find((i) => i.nom === nom)?.produits ?? [];
  // moto, location et pack n'ont pas de modèle de score
  const aUnScore = visibles("score_appetence_moyen").includes(produit);
  const kpi = useRequete({
    outil: "donnees",
    indicateurs: [
      { nom: "nb_clients" }, { nom: "nb_detenteurs", produit }, { nom: "taux_detention", produit },
      ...(aUnScore ? [{ nom: "score_appetence_moyen", produit }] : []),
    ],
  });
  const cartes = [
    { cle: "nb_clients", libelle: "Clients" },
    { cle: `nb_detenteurs_${produit}`, libelle: "Détenteurs" },
    { cle: `taux_detention_${produit}`, libelle: "Taux de détention" },
    ...(aUnScore ? [{ cle: `score_appetence_moyen_${produit}`, libelle: "Score d’appétence moyen" }] : []),
  ];
  return (
    <>
      <div className="page-outils">
        <p>{nomProduit(produit)} · données synthétiques · aucun résultat sur moins de {acces.k} clients</p>
      </div>
      {kpi.erreur && <p role="alert">{kpi.erreur}</p>}
      <div className="kpi-grid">
        {cartes.map((c) => (
          <div key={c.cle} className="kpi-card">
            <span className="kpi-label">{c.libelle}</span>
            <span className="kpi-value num">{kpi.lignes?.[0] ? formater(c.cle, kpi.lignes[0][c.cle]) : "…"}</span>
          </div>
        ))}
      </div>
      <Detention titre="Détention par segment" dimension="segment" produit={produit} />
      <Detention titre="Détention par wilaya" dimension="wilaya" produit={produit} />
      {aUnScore ? (
        <>
          <Potentiel produit={produit} />
          <Repartition produit={produit} />
        </>
      ) : (
        <p>Aucun modèle de score n’existe pour ce produit : ni potentiel ni répartition du score.</p>
      )}
      <VentesCroisees produits={visibles("taux_detention")} mien={produit} />
    </>
  );
}

function Detention({ titre, dimension, produit }: { titre: string; dimension: string; produit: string }) {
  const q = useRequete({ outil: "donnees", indicateurs: [{ nom: "taux_detention", produit }], dimensions: [dimension], limite: 100 });
  const signature = JSON.stringify(q.lignes ?? []);
  const option = useMemo(() => {
    const paires = (JSON.parse(signature) as Ligne[])
      .map((l) => [String(l[dimension]), Math.round(Number(l[`taux_detention_${produit}`]) * 1000) / 10] as const)
      .sort((x, y) => x[1] - y[1]);
    return {
      grid: { containLabel: true, left: 14, right: 40, top: 4, bottom: 4 },
      xAxis: { type: "value", axisLabel: { formatter: "{value} %" } },
      yAxis: { type: "category", data: paires.map((p) => p[0]) },
      series: [{ type: "bar", data: paires.map((p) => p[1]), label: { show: true, position: "right", formatter: "{c} %" } }],
    };
  }, [signature, dimension, produit]);
  return (
    <Bloc titre={titre} etat={q}>
      <Graphe option={option} hauteur={Math.max(180, (q.lignes?.length ?? 0) * 22 + 40)} description={`${titre} : ${nomProduit(produit)}`} />
    </Bloc>
  );
}

function Potentiel({ produit }: { produit: string }) {
  const filtres = [
    { champ: `detient_${produit}`, op: "=", valeur: false },
    { champ: `score_appetence_${produit}`, op: ">=", valeur: SEUIL },
  ];
  const total = useRequete({ outil: "donnees", indicateurs: [{ nom: "nb_clients" }], filtres });
  const segments = useRequete({ outil: "donnees", indicateurs: [{ nom: "nb_clients" }], dimensions: ["segment"], filtres });
  return (
    <Bloc titre="Potentiel" sousTitre={`Non-détenteurs avec un score d’appétence d’au moins ${formater("score", SEUIL)}`}
      etat={{ enCours: total.enCours || segments.enCours, erreur: total.erreur ?? segments.erreur, masques: segments.masques, vide: total.vide }}>
      <p className="kpi-value num">{total.lignes?.[0] ? formater("nb_clients", total.lignes[0].nb_clients) : "—"} clients</p>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Segment</th><th>Clients</th></tr></thead>
          <tbody>
            {segments.lignes?.map((l) => (
              <tr key={String(l.segment)}><td>{l.segment}</td><td className="num">{formater("nb_clients", l.nb_clients)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloc>
  );
}

/** Une requête par tranche : des groupes disjoints, que la garde anti-recoupement autorise. */
function useTranche(produit: string, i: number) {
  const champ = `score_appetence_${produit}`;
  const haut = TRANCHES[i + 1];
  return useRequete({
    outil: "donnees",
    indicateurs: [{ nom: "nb_clients" }],
    filtres: [{ champ, op: ">=", valeur: TRANCHES[i] }, ...(haut ? [{ champ, op: "<", valeur: haut }] : [])],
  });
}

function Repartition({ produit }: { produit: string }) {
  const tranches = [useTranche(produit, 0), useTranche(produit, 1), useTranche(produit, 2), useTranche(produit, 3), useTranche(produit, 4)];
  const signature = JSON.stringify(tranches.map((t) => t.lignes?.[0]?.nb_clients ?? null));
  const option = useMemo(() => ({
    xAxis: { type: "category", data: TRANCHES.map((t) => `${formater("score", t)} à ${formater("score", TRANCHES[TRANCHES.indexOf(t) + 1] ?? 1)}`) },
    yAxis: { type: "value" },
    series: [{ name: "Clients", type: "bar", data: JSON.parse(signature), label: { show: true, position: "top" } }],
  }), [signature]);
  return (
    <Bloc titre="Répartition du score d’appétence" sousTitre="Nombre de clients par tranche de score"
      etat={{ enCours: tranches.some((t) => t.enCours), erreur: tranches.find((t) => t.erreur)?.erreur }}>
      <Graphe option={option} description={`Répartition du score d’appétence : ${nomProduit(produit)}`} />
    </Bloc>
  );
}

/** Les détenteurs d'un produit (ligne) : quelle part détient chacun des autres (colonnes). */
function LigneCroisee({ detenu, produits, mien }: { detenu: string; produits: string[]; mien: string }) {
  const lot = (i: number) => ({
    outil: "donnees" as const,
    indicateurs: produits.slice(i * 4, i * 4 + 4).map((produit) => ({ nom: "taux_detention", produit })),
    filtres: [{ champ: `detient_${detenu}`, op: "=", valeur: true }],
  });
  const a = useRequete(lot(0));
  const b = useRequete(lot(1), produits.length > 4);
  const c = useRequete(lot(2), produits.length > 8);
  const erreur = a.erreur ?? b.erreur ?? c.erreur;
  const valeurs: Ligne = { ...a.lignes?.[0], ...b.lignes?.[0], ...c.lignes?.[0] };
  return (
    <tr>
      <th scope="row">{detenu === mien ? <strong>{nomProduit(detenu)}</strong> : nomProduit(detenu)}</th>
      {erreur ? <td colSpan={produits.length}>{erreur}</td> : produits.map((p) => {
        const v = valeurs[`taux_detention_${p}`];
        if (p === detenu || typeof v !== "number") return <td key={p} className="num">—</td>;
        return <td key={p} className="num" style={{ background: `rgba(36, 87, 102, ${v * 0.6})`, color: v > 0.6 ? "#fff" : undefined }}>{formater("taux_", v)}</td>;
      })}
    </tr>
  );
}

function VentesCroisees({ produits, mien }: { produits: string[]; mien: string }) {
  const [charge, setCharge] = useState(false);
  return (
    <Bloc titre="Ventes croisées" sousTitre="Parmi les détenteurs du produit en ligne, part de ceux qui détiennent le produit en colonne" etat={{ enCours: false }}>
      {!charge ? (
        <button type="button" className="btn btn-secondary btn-sm" onClick={() => setCharge(true)}>Calculer la matrice</button>
      ) : (
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Détenteurs de</th>{produits.map((p) => <th key={p}>{nomProduit(p)}</th>)}</tr></thead>
            <tbody>{produits.map((p) => <LigneCroisee key={p} detenu={p} produits={produits} mien={mien} />)}</tbody>
          </table>
        </div>
      )}
    </Bloc>
  );
}
