"use client";
import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { Bloc, Graphe, ReserveDirection } from "@/components/Blocs";
import { api } from "@/lib/api";
import { formater } from "@/lib/libelles";
import { Ligne, useRequete } from "@/lib/requetes";
import type { MesAcces } from "@/lib/types";

const INDICATEURS = [
  { nom: "nb_clients" }, { nom: "part_actifs" }, { nom: "score_attrition_moyen" }, { nom: "taux_detention", produit: "appli" },
];
const CARTES = [
  { cle: "nb_clients", libelle: "Clients", aide: "Portefeuille Retail" },
  { cle: "part_actifs", libelle: "Clients actifs", aide: "Part du portefeuille" },
  { cle: "taux_detention_appli", libelle: "Digitalisation", aide: "Détention de l’application mobile" },
  { cle: "score_attrition_moyen", libelle: "Score d’attrition moyen", aide: "De 0 (faible) à 1 (fort)" },
];
const PRODUITS: Record<string, string> = {
  cheque_115: "Compte chèque", devise_122: "Compte devise", ccp_128: "Compte CCP", pack: "Pack", epargne: "Épargne",
  carte: "Carte", appli: "Application mobile", ppi: "Crédit immobilier", ppo: "Crédit consommation", moto: "Crédit moto", location: "Location",
};
const pourcent = (v: unknown) => Math.round(Number(v) * 1000) / 10;

function Comparatif({ titre, dimension }: { titre: string; dimension: string }) {
  const q = useRequete({ outil: "donnees", indicateurs: INDICATEURS, dimensions: [dimension] });
  return (
    <Bloc titre={titre} etat={q}>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>{titre.replace("Par ", "")}</th>{CARTES.map((c) => <th key={c.cle}>{c.libelle}</th>)}</tr></thead>
          <tbody>
            {q.lignes?.map((l) => (
              <tr key={String(l[dimension])}>
                <td>{l[dimension]}</td>
                {CARTES.map((c) => <td key={c.cle} className="num">{formater(c.cle, l[c.cle])}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloc>
  );
}

/** Une requête compte 4 indicateurs au plus : les 11 produits passent en 3 requêtes. */
function DetentionProduits({ produits }: { produits: string[] }) {
  const lot = (i: number) => produits.slice(i * 4, i * 4 + 4).map((produit) => ({ nom: "taux_detention", produit }));
  const a = useRequete({ outil: "donnees", indicateurs: lot(0) }, lot(0).length > 0);
  const b = useRequete({ outil: "donnees", indicateurs: lot(1) }, lot(1).length > 0);
  const c = useRequete({ outil: "donnees", indicateurs: lot(2) }, lot(2).length > 0);
  const valeurs: Ligne = { ...a.lignes?.[0], ...b.lignes?.[0], ...c.lignes?.[0] };
  const signature = JSON.stringify(valeurs);
  const option = useMemo(() => {
    const paires = Object.entries(JSON.parse(signature) as Ligne)
      .map(([cle, v]) => [PRODUITS[cle.replace("taux_detention_", "")] ?? cle, pourcent(v)] as const)
      .sort((x, y) => x[1] - y[1]);
    return {
      grid: { containLabel: true, left: 14, right: 40, top: 4, bottom: 4 },
      xAxis: { type: "value", axisLabel: { formatter: "{value} %" } },
      yAxis: { type: "category", data: paires.map((p) => p[0]) },
      series: [{ type: "bar", data: paires.map((p) => p[1]), label: { show: true, position: "right", formatter: "{c} %" } }],
    };
  }, [signature]);
  return (
    <Bloc titre="Détention par produit" sousTitre="Part des clients qui détiennent chaque produit" etat={{ enCours: a.enCours || b.enCours || c.enCours, erreur: a.erreur ?? b.erreur ?? c.erreur }}>
      <Graphe option={option} hauteur={320} description="Taux de détention de chaque produit" />
    </Bloc>
  );
}

function Flux() {
  const q = useRequete({ outil: "donnees", indicateurs: [{ nom: "debit_moyen" }, { nom: "credit_moyen" }], dimensions: ["mois"] });
  const option = useMemo(() => ({
    legend: { top: 0 },
    xAxis: { type: "category", data: q.lignes?.map((l) => String(l.mois).split("-").reverse().join("/")) },
    yAxis: { type: "value", scale: true },
    series: [
      { name: "Débit moyen (DA)", type: "line", data: q.lignes?.map((l) => Math.round(Number(l.debit_moyen))) },
      { name: "Crédit moyen (DA)", type: "line", data: q.lignes?.map((l) => Math.round(Number(l.credit_moyen))) },
    ],
  }), [JSON.stringify(q.lignes)]);
  return (
    <Bloc titre="Flux mensuels" sousTitre="Montant moyen par client et par mois" etat={q}>
      <Graphe option={option} description="Évolution mensuelle du débit et du crédit moyens" />
    </Bloc>
  );
}

export default function TableauDeBord() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  return <ReserveDirection famille={a?.famille}>{a && <Contenu acces={a} />}</ReserveDirection>;
}

function Contenu({ acces }: { acces: MesAcces }) {
  const kpi = useRequete({ outil: "donnees", indicateurs: INDICATEURS });
  const produits = acces.indicateurs.find((i) => i.nom === "taux_detention")?.produits ?? [];
  return (
    <>
      <div className="page-outils">
        <p>Données synthétiques · aucun résultat sur moins de {acces.k} clients · édité le {new Date().toLocaleDateString("fr-FR")}</p>
        <button type="button" className="btn btn-secondary btn-sm no-print" onClick={() => window.print()}>Exporter en PDF</button>
      </div>
      {kpi.erreur && <p role="alert">{kpi.erreur}</p>}
      <div className="kpi-grid">
        {CARTES.map((c) => (
          <div key={c.cle} className="kpi-card">
            <span className="kpi-label">{c.libelle}</span>
            <span className="kpi-value num">{kpi.lignes?.[0] ? formater(c.cle, kpi.lignes[0][c.cle]) : "…"}</span>
            <span className="kpi-foot">{c.aide}</span>
          </div>
        ))}
      </div>
      <DetentionProduits produits={produits} />
      <Comparatif titre="Par segment" dimension="segment" />
      <Comparatif titre="Par catégorie de client" dimension="categorie_client" />
      <Flux />
    </>
  );
}
