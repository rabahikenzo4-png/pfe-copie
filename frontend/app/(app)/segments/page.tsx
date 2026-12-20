"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Reserve } from "@/components/Blocs";
import { Filtre, FILTRES, Filtres, filtresIncomplets, versApi } from "@/components/Filtres";
import { api } from "@/lib/api";
import { formater } from "@/lib/libelles";
import { RequeteSemantique, useRequete } from "@/lib/requetes";
import type { MesAcces } from "@/lib/types";

export default function Segments() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  return <Reserve attendue="MKT" famille={a?.famille}>{a && <Contenu acces={a} />}</Reserve>;
}

const PAR_DIMENSION = ["segment", "categorie_client", "tranche_age", "wilaya"];

function Contenu({ acces }: { acces: MesAcces }) {
  const [filtres, setFiltres] = useState<Filtre[]>([]);
  const [compte, setCompte] = useState<Filtre[] | null>(null);
  // valeurs proposées dans les listes : une requête d'effectifs par axe
  const axe = (d: string) => ({ outil: "donnees" as const, indicateurs: [{ nom: "nb_clients" }], dimensions: [d], limite: 100 });
  const listes = [useRequete(axe(PAR_DIMENSION[0])), useRequete(axe(PAR_DIMENSION[1])), useRequete(axe(PAR_DIMENSION[2])), useRequete(axe(PAR_DIMENSION[3]))];
  const valeurs = (champ: string) => (listes[PAR_DIMENSION.indexOf(champ)]?.lignes ?? []).map((l) => String(l[champ])).sort();
  return (
    <>
      <div className="page-outils">
        <p>Effectifs sur données synthétiques · aucun résultat sur moins de {acces.k} clients · chaque comptage est journalisé</p>
      </div>
      <section className="card">
        <div className="card-header"><div><h3>Constructeur de segments</h3><p>Jusqu’à 5 critères, tous vérifiés à la fois</p></div></div>
        <div className="card-body">
          <Filtres filtres={filtres} changer={setFiltres} valeurs={valeurs} noms={Object.keys(FILTRES)} />
          <button type="button" className="btn btn-secondary btn-sm" style={{ marginTop: 10 }}
            disabled={!filtres.length || filtresIncomplets(filtres)} onClick={() => setCompte(filtres)}>Compter</button>
        </div>
      </section>
      {compte && <Effectif filtres={compte} />}
    </>
  );
}

function Effectif({ filtres }: { filtres: Filtre[] }) {
  const base: RequeteSemantique = { outil: "donnees", indicateurs: [{ nom: "nb_clients" }], filtres: versApi(filtres) };
  const total = useRequete(base);
  const segments = useRequete({ ...base, dimensions: ["segment"] });
  return (
    <section className="card" aria-live="polite">
      <div className="card-header"><div><h3>Effectif du segment</h3></div></div>
      <div className="card-body">
        {total.erreur ? <p role="alert">{total.erreur}</p> : total.enCours ? <p aria-busy="true">Chargement…</p> : (
          <p className="kpi-value num">{total.lignes?.[0] ? `${formater("nb_clients", total.lignes[0].nb_clients)} clients` : "Moins de 15 clients"}</p>
        )}
        {segments.erreur ? <p role="alert">{segments.erreur}</p> : (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Segment</th><th>Clients</th></tr></thead>
              <tbody>
                {segments.lignes?.map((l) => <tr key={String(l.segment)}><td>{l.segment}</td><td className="num">{formater("nb_clients", l.nb_clients)}</td></tr>)}
              </tbody>
            </table>
          </div>
        )}
        {!!segments.masques && <p className="msg-footer-meta">{segments.masques} groupe(s) trop petit(s) masqué(s)</p>}
      </div>
    </section>
  );
}
