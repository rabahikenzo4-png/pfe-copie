"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import type { MesAcces } from "@/lib/types";

export default function Acces() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  if (!a) return null;
  return (
    <div className="card">
      <div className="card-header"><div><h3>{a.poste_libelle}</h3><p>Décidé par la matrice d’accès, jamais par l’assistant.</p></div></div>
      <div className="table-wrap">
        <table className="data-table">
          <thead><tr><th>Données</th><th>Sensibilité</th><th>Ce que vous pouvez voir</th></tr></thead>
          <tbody>
            {a.groupes.map((g) => (
              <tr key={g.groupe}>
                <td><strong>{g.libelle}</strong><div style={{ color: "var(--sga-muted)", fontSize: 11.5 }}>{g.colonnes.join(", ")}</div></td>
                <td><span className={`sens-badge sens-${g.sensibilite.toLowerCase()}`}><span className="sens-dot" />{g.sensibilite}</span></td>
                <td>{g.explication}{g.export && g.mode !== "EXPORT_FINALISE" && " Exportable dans une campagne validée."}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
