"use client";
import { useQuery } from "@tanstack/react-query";
import { Reserve } from "@/components/Blocs";
import { api } from "@/lib/api";
import { criteresEnClair, ExportCiblage } from "@/lib/campagnes";
import { dateFr, formater } from "@/lib/libelles";
import type { MesAcces } from "@/lib/types";

export default function Exports() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  return <Reserve attendue="AUD" famille={a?.famille}><Contenu /></Reserve>;
}

function Contenu() {
  const q = useQuery({ queryKey: ["aud-exports"], queryFn: () => api<{ exports: (ExportCiblage & { campagne: string })[] }>("/api/aud/exports") });
  return (
    <section className="card">
      <div className="card-header"><div><h3>Exports de ciblage</h3><p>Critères et validations. Aucune liste de clients n’est conservée.</p></div></div>
      <div className="card-body">
        {q.error && <p role="alert">{q.error.message}</p>}
        {q.data && !q.data.exports.length && <p>Aucun export demandé.</p>}
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>Campagne</th><th>Critères</th><th>Clients</th><th>Demandé par</th><th>Validé par</th><th>Le</th></tr></thead>
            <tbody>
              {q.data?.exports.map((e) => (
                <tr key={e.id_export}>
                  <td>{e.campagne}</td><td>{criteresEnClair(e.criteres)}</td><td className="num">{formater("nb_clients", e.nb_lignes)}</td>
                  <td>{e.demande_par}</td><td>{e.valide_par ?? "En attente"}</td><td>{dateFr(e.cree_le)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </section>
  );
}
