"use client";
import { useQuery } from "@tanstack/react-query";
import { Bloc, Reserve } from "@/components/Blocs";
import { api } from "@/lib/api";
import { formater } from "@/lib/libelles";
import { useRequete } from "@/lib/requetes";
import type { MesAcces } from "@/lib/types";

const SEUIL = 0.7;
const A_RISQUE = [{ champ: "score_attrition", op: ">=", valeur: SEUIL }];

export default function Retention() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  return <Reserve attendue="MKT" famille={a?.famille}>{a && <Contenu k={a.k} />}</Reserve>;
}

function Contenu({ k }: { k: number }) {
  const total = useRequete({ outil: "donnees", indicateurs: [{ nom: "nb_clients" }], filtres: A_RISQUE });
  return (
    <>
      <div className="page-outils">
        <p>Clients à risque : score d’attrition d’au moins {formater("score", SEUIL)} · aucun résultat sur moins de {k} clients</p>
      </div>
      {total.erreur && <p role="alert">{total.erreur}</p>}
      <div className="kpi-grid">
        <div className="kpi-card">
          <span className="kpi-label">Clients à risque</span>
          <span className="kpi-value num">{total.lignes?.[0] ? formater("nb_clients", total.lignes[0].nb_clients) : "…"}</span>
        </div>
      </div>
      <Repartition titre="Par segment" dimension="segment" />
      <Repartition titre="Par wilaya" dimension="wilaya" />
    </>
  );
}

function Repartition({ titre, dimension }: { titre: string; dimension: string }) {
  const q = useRequete({ outil: "donnees", indicateurs: [{ nom: "nb_clients" }], dimensions: [dimension], filtres: A_RISQUE, limite: 100 });
  const lignes = [...(q.lignes ?? [])].sort((x, y) => Number(y.nb_clients) - Number(x.nb_clients));
  return (
    <Bloc titre={titre} etat={q}>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>{titre.replace("Par ", "")}</th><th>Clients à risque</th></tr></thead>
          <tbody>
            {lignes.map((l) => <tr key={String(l[dimension])}><td>{l[dimension]}</td><td className="num">{formater("nb_clients", l.nb_clients)}</td></tr>)}
          </tbody>
        </table>
      </div>
    </Bloc>
  );
}
