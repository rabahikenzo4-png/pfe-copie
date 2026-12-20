"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Bloc, Reserve } from "@/components/Blocs";
import { api } from "@/lib/api";
import { dateHeure, etatDe, Revue, useAudit, useFamille } from "@/lib/audit";
import { POSTES } from "@/lib/libelles";
import type { Moi } from "@/lib/types";

const DECISIONS = { confirme: "Confirmé", a_revoquer: "À révoquer" } as const;

export default function Page() {
  return <Reserve attendue="AUD" famille={useFamille()}><Contenu /></Reserve>;
}

function Contenu() {
  const maintenant = new Date(), annee = maintenant.getFullYear();
  const [campagne, setCampagne] = useState(`${annee}-T${Math.floor(maintenant.getMonth() / 3) + 1}`);
  const moi = useQuery({ queryKey: ["moi"], queryFn: () => api<Moi>("/api/moi") }).data;
  const url = `/api/aud/revues/${campagne}`;
  const q = useAudit<Revue[]>(url);
  const cache = useQueryClient();
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [erreur, setErreur] = useState("");
  const revus = q.data?.filter((c) => c.decision).length ?? 0;

  async function decider(sub: string, decision: keyof typeof DECISIONS) {
    setErreur("");
    try {
      await api(`${url}/${sub}`, { decision, commentaire: notes[sub]?.trim() || null });
      await cache.invalidateQueries({ queryKey: ["aud", url] });
    } catch (e) {
      setErreur((e as Error).message);
    }
  }

  return (
    <Bloc titre="Revue des accès" sousTitre={q.data ? `${revus} comptes revus sur ${q.data.length}. « À révoquer » ne révoque pas : cela se fait dans Comptes.` : undefined} etat={etatDe(q)}>
      <div className="filtres">
        <label>Campagne
          <select className="input" value={campagne} onChange={(e) => setCampagne(e.target.value)}>
            {[annee, annee - 1].flatMap((a) => [4, 3, 2, 1].map((t) => <option key={`${a}-T${t}`}>{`${a}-T${t}`}</option>))}
          </select>
        </label>
      </div>
      {erreur && <p role="alert">{erreur}</p>}
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Personne</th><th>Poste</th><th>Décision</th><th>Commentaire</th><th><span className="sr-only">Actions</span></th></tr></thead>
          <tbody>
            {q.data?.map((c) => (
              <tr key={c.sub}>
                <td>{c.prenom} {c.nom}{!c.actif && " (bloqué)"}</td><td>{POSTES[c.poste] ?? c.poste}</td>
                <td>{c.decision ? <>{DECISIONS[c.decision]}<br /><span className="msg-footer-meta">{c.revu_par}, {dateHeure(c.revu_le)}</span></> : "—"}</td>
                <td>{c.sub === moi?.sub ? "Votre compte : revu par un autre auditeur" : <input className="input" aria-label={`Commentaire sur ${c.prenom} ${c.nom}`} maxLength={200} value={notes[c.sub] ?? c.commentaire ?? ""} onChange={(e) => setNotes({ ...notes, [c.sub]: e.target.value })} />}</td>
                <td>{c.sub !== moi?.sub && (Object.keys(DECISIONS) as (keyof typeof DECISIONS)[]).map((d) => (
                  <button key={d} type="button" className="btn btn-secondary btn-xs" onClick={() => decider(c.sub, d)}>{DECISIONS[d]}</button>
                ))}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Bloc>
  );
}
