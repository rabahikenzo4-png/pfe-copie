"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { MOTIFS } from "@/lib/libelles";
import type { Question } from "@/lib/types";

const STATUTS = { ok: ["Répondue", "status-ok"], refus: ["Refusée", "status-refusal"], erreur: ["Erreur", "status-muted"] };

export default function Questions() {
  const { data, isError, error } = useQuery({ queryKey: ["questions"], queryFn: () => api<{ questions: Question[] }>("/api/mes-questions") });
  if (isError) return <div className="notice-box">{error.message}</div>;
  if (!data) return <p>Chargement…</p>;
  if (!data.questions.length) return <div className="notice-box">Aucune question pour le moment. Posez-en une au Copilot.</div>;
  return (
    <div className="card">
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Date</th><th>Question</th><th>Résultat</th><th>Audit</th></tr></thead>
          <tbody>
            {data.questions.map((q) => (
              <tr key={q.audit_seq}>
                <td className="num">{new Date(q.date).toLocaleString("fr-FR")}</td>
                <td>{q.question}</td>
                <td><span className={`status-pill ${STATUTS[q.statut][1]}`}>{STATUTS[q.statut][0]}</span>{q.motif && <div style={{ fontSize: 11.5 }}>{MOTIFS[q.motif] ?? q.motif}</div>}</td>
                <td className="num">n° {q.audit_seq}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
