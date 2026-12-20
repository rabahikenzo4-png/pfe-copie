"use client";
import { Bloc, Reserve } from "@/components/Blocs";
import { dateHeure, etatDe, useAudit, useFamille } from "@/lib/audit";
import { MOTIFS } from "@/lib/libelles";

interface Refus { motifs: { motif: string; statut: string; total: number }[] }
interface Alerte { seq: number; date: string; sub: string; famille: string; ecart: number; requete_seq: number; question: string; avec_seq: number; avec_question: string }

export default function Page() {
  return <Reserve attendue="AUD" famille={useFamille()}><Contenu /></Reserve>;
}

function Contenu() {
  const refus = useAudit<Refus>("/api/aud/refus");
  const alertes = useAudit<{ alertes: Alerte[] }>("/api/aud/alertes-inference");
  const max = Math.max(1, ...(refus.data?.motifs.map((m) => m.total) ?? []));
  const requete = (seq: number, texte: string) => `n° ${seq} : ${texte || "requête de tableau de bord"}`;
  return (
    <>
      <Bloc titre="Refus par motif" sousTitre="Depuis le début du journal" etat={etatDe(refus)}>
        {refus.data?.motifs.length === 0 && <p>Aucun refus.</p>}
        {refus.data?.motifs.map((m) => (
          <div key={m.motif + m.statut} className="barre-motif">
            <span>{MOTIFS[m.motif] ?? m.motif}{m.statut === "erreur" ? " (erreur technique)" : ""}</span>
            <div className="mini-bar-track"><div className="mini-bar-fill" style={{ width: `${(m.total / max) * 100}%` }} /></div>
            <strong className="num">{m.total}</strong>
          </div>
        ))}
      </Bloc>
      <Bloc titre="Alertes de recoupement" sousTitre="Deux résultats dont la différence aurait isolé moins de 15 clients" etat={etatDe(alertes)}>
        {alertes.data?.alertes.length === 0 ? <p>Aucune alerte.</p> : (
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Date</th><th>Utilisateur</th><th>Écart (clients)</th><th>Requête bloquée</th><th>Comparée à</th></tr></thead>
              <tbody>
                {alertes.data?.alertes.map((a) => (
                  <tr key={a.seq}>
                    <td>{dateHeure(a.date)}</td><td>{a.sub} ({a.famille})</td><td className="num">{a.ecart}</td>
                    <td>{requete(a.requete_seq, a.question)}</td><td>{requete(a.avec_seq, a.avec_question)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Bloc>
    </>
  );
}
