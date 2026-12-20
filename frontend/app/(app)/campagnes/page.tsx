"use client";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Reserve } from "@/components/Blocs";
import { Filtre, FILTRES, Filtres, filtresIncomplets, versApi } from "@/components/Filtres";
import { api } from "@/lib/api";
import { Campagne, criteresEnClair } from "@/lib/campagnes";
import { dateFr, formater } from "@/lib/libelles";
import { useRequete } from "@/lib/requetes";
import type { MesAcces, Moi } from "@/lib/types";

const CRITERES = Object.keys(FILTRES).filter((n) => ["wilaya", "tranche_age", "score_attrition"].includes(n) || n.startsWith("score_appetence_"));

export default function Campagnes() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  const { data: m } = useQuery({ queryKey: ["moi"], queryFn: () => api<Moi>("/api/moi") });
  return <Reserve attendue="MKT" famille={a?.famille}>{a && m && <Contenu k={a.k} moi={m.sub} />}</Reserve>;
}

function Contenu({ k, moi }: { k: number; moi: string }) {
  const cache = useQueryClient();
  const liste = useQuery({ queryKey: ["campagnes"], queryFn: () => api<{ campagnes: Campagne[] }>("/api/mkt/campagnes") });
  const relire = () => cache.invalidateQueries({ queryKey: ["campagnes"] });
  const valider = useMutation({ mutationFn: (id: number) => api(`/api/mkt/exports/${id}/valider`, {}), onSuccess: relire });
  const campagnes = liste.data?.campagnes ?? [];
  const exports = campagnes.flatMap((c) => c.exports.map((e) => ({ ...e, campagne: c.nom }))).reverse();
  return (
    <>
      <div className="page-outils">
        <p>Exports de ciblage · au moins {k} clients · validés par une seconde personne · chaque étape est journalisée</p>
      </div>
      <Nouvelle apres={relire} />
      {campagnes.length > 0 && <Demande campagnes={campagnes} apres={relire} />}
      <section className="card">
        <div className="card-header"><div><h3>Suivi des exports</h3></div></div>
        <div className="card-body">
          {liste.error && <p role="alert">{liste.error.message}</p>}
          {valider.error && <p role="alert">{valider.error.message}</p>}
          {liste.data && !exports.length && <p>Aucun export demandé.</p>}
          {exports.length > 0 && (
            <div className="table-wrap">
              <table className="data-table">
                <thead><tr><th>Campagne</th><th>Critères</th><th>Clients</th><th>Demandé par</th><th>Le</th><th>État</th></tr></thead>
                <tbody>
                  {exports.map((e) => (
                    <tr key={e.id_export}>
                      <td>{e.campagne}</td>
                      <td>{criteresEnClair(e.criteres)}</td>
                      <td className="num">{formater("nb_clients", e.nb_lignes)}</td>
                      <td>{e.demande_par === moi ? "Vous" : e.demande_par}</td>
                      <td>{dateFr(e.cree_le)}</td>
                      <td>
                        {!e.valide_par && e.demande_par === moi && "En attente d’un autre membre"}
                        {!e.valide_par && e.demande_par !== moi && (
                          <button type="button" className="btn btn-secondary btn-xs" disabled={valider.isPending} onClick={() => valider.mutate(e.id_export)}>Valider</button>
                        )}
                        {e.valide_par && e.demande_par === moi && <a className="btn btn-secondary btn-xs" href={`/api/mkt/exports/${e.id_export}/fichier`} download>Télécharger le CSV</a>}
                        {e.valide_par && e.demande_par !== moi && `Validé par ${e.valide_par === moi ? "vous" : e.valide_par}`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </>
  );
}

function Nouvelle({ apres }: { apres: () => void }) {
  const [nom, setNom] = useState("");
  const creer = useMutation({ mutationFn: () => api("/api/mkt/campagnes", { nom }), onSuccess: () => { setNom(""); apres(); } });
  return (
    <section className="card">
      <div className="card-header"><div><h3>Nouvelle campagne</h3></div></div>
      <div className="card-body">
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <input aria-label="Nom de la campagne" placeholder="Nom de la campagne" maxLength={80} value={nom} onChange={(e) => setNom(e.target.value)} />
          <button type="button" className="btn btn-secondary btn-sm" disabled={nom.trim().length < 3 || creer.isPending} onClick={() => creer.mutate()}>Créer</button>
        </div>
        {creer.error && <p role="alert">{creer.error.message}</p>}
      </div>
    </section>
  );
}

type Reponse = { statut: "ok" | "refus" | "erreur"; nb_lignes?: number; explication?: string };

function Demande({ campagnes, apres }: { campagnes: Campagne[]; apres: () => void }) {
  const [campagne, setCampagne] = useState(0);
  const [filtres, setFiltres] = useState<Filtre[]>([]);
  const axe = (d: string) => ({ outil: "donnees" as const, indicateurs: [{ nom: "nb_clients" }], dimensions: [d], limite: 100 });
  const wilayas = useRequete(axe("wilaya"));
  const tranches = useRequete(axe("tranche_age"));
  const valeurs = (champ: string) => ((champ === "wilaya" ? wilayas : tranches).lignes ?? []).map((l) => String(l[champ])).sort();
  const id = campagne || campagnes[campagnes.length - 1].id_campagne;
  const demander = useMutation({
    mutationFn: () => api<Reponse>("/api/mkt/exports", { id_campagne: id, requete_semantique: { outil: "donnees", filtres: versApi(filtres) } }),
    onSuccess: apres,
  });
  const r = demander.data;
  return (
    <section className="card">
      <div className="card-header"><div><h3>Demander un export</h3><p>Critères permis : wilaya, tranche d’âge et scores. Le fichier contient le radical.</p></div></div>
      <div className="card-body">
        <label style={{ display: "block", marginBottom: 8 }}>Campagne{" "}
          <select value={id} onChange={(e) => setCampagne(Number(e.target.value))}>
            {campagnes.map((c) => <option key={c.id_campagne} value={c.id_campagne}>{c.nom}</option>)}
          </select>
        </label>
        <Filtres filtres={filtres} changer={(f) => { setFiltres(f); demander.reset(); }} valeurs={valeurs} noms={CRITERES} premier="wilaya" />
        <button type="button" className="btn btn-secondary btn-sm" style={{ marginTop: 10 }}
          disabled={!filtres.length || filtresIncomplets(filtres) || demander.isPending} onClick={() => demander.mutate()}>Demander</button>
        <div aria-live="polite">
          {demander.error && <p role="alert">{demander.error.message}</p>}
          {r?.statut === "ok" && <p>Demande enregistrée : {formater("nb_clients", r.nb_lignes!)} clients. Elle attend la validation d’un autre membre.</p>}
          {r && r.statut !== "ok" && <p role="alert">{r.explication}</p>}
        </div>
      </div>
    </section>
  );
}
