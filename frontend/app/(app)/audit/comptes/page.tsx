"use client";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Bloc, Fenetre, Reserve } from "@/components/Blocs";
import { api } from "@/lib/api";
import { Compte, dateHeure, etatDe, useAudit, useFamille } from "@/lib/audit";
import { dateFr, POSTES } from "@/lib/libelles";
import type { Moi } from "@/lib/types";

export default function Page() {
  return <Reserve attendue="AUD" famille={useFamille()}><Contenu /></Reserve>;
}

const statut = (c: Compte) => (!c.actif ? "Bloqué" : c.verrouille ? "Verrouillé" : "Actif");

function Contenu() {
  const moi = useQuery({ queryKey: ["moi"], queryFn: () => api<Moi>("/api/moi") }).data;
  const q = useAudit<Compte[]>("/api/aud/comptes");
  const cache = useQueryClient();
  const [cible, setCible] = useState<Compte>();
  const [motif, setMotif] = useState("");
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const fermer = () => { setCible(undefined); setMotif(""); setErreur(""); };

  async function revoquer() {
    setEnvoi(true);
    try {
      await api(`/api/aud/comptes/${cible!.sub}/revocation`, { motif: motif.trim() });
      fermer();
      await cache.invalidateQueries({ queryKey: ["aud"] });
    } catch (e) {
      setErreur((e as Error).message);
    } finally {
      setEnvoi(false);
    }
  }

  return (
    <Bloc titre="Comptes" sousTitre="L’audit révoque, mais ne crée ni ne modifie aucun compte" etat={etatDe(q)}>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Personne</th><th>Poste</th><th>Famille</th><th>État</th><th>Dernière connexion</th><th>Échéance</th><th><span className="sr-only">Action</span></th></tr></thead>
          <tbody>
            {q.data?.map((c) => (
              <tr key={c.sub}>
                <td>{c.prenom} {c.nom}<br /><span className="mono">{c.login}</span></td>
                <td>{POSTES[c.poste] ?? c.poste}</td><td>{c.famille}</td>
                <td>{statut(c)}{c.motif_desactivation ? ` : ${c.motif_desactivation}` : ""}</td>
                <td>{dateHeure(c.derniere_connexion)}</td>
                <td>{c.valid_until ? `${dateFr(c.valid_until)}${c.echeance_proche ? " (proche)" : ""}` : "—"}</td>
                <td>{c.actif && c.sub !== moi?.sub && <button type="button" className="btn btn-secondary btn-xs" onClick={() => setCible(c)}>Révoquer</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {cible && (
        <Fenetre titre={`Révoquer ${cible.prenom} ${cible.nom} ?`} fermer={fermer} pied={<>
          <button type="button" className="btn btn-secondary btn-sm" onClick={fermer}>Annuler</button>
          <button type="button" className="btn btn-primary btn-sm" disabled={envoi || motif.trim().length < 3} onClick={revoquer}>Révoquer et bloquer</button>
        </>}>
          <p>Ses sessions sont fermées et son compte est bloqué. Seul un administrateur peut le rouvrir, en ligne de commande.</p>
          <label className="champ">Motif (3 caractères au moins)<textarea className="input" maxLength={200} autoFocus value={motif} onChange={(e) => setMotif(e.target.value)} /></label>
          {erreur && <p role="alert">{erreur}</p>}
        </Fenetre>
      )}
    </Bloc>
  );
}
