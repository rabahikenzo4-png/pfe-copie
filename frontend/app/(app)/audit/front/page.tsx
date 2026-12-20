"use client";
import { useMemo, useState } from "react";
import { Bloc, Graphe, Reserve } from "@/components/Blocs";
import { etatDe, useAudit, useFamille } from "@/lib/audit";

interface Objectifs { couverture: number; exposition: number; complexite: number }
interface Front {
  corpus: { statut: "brouillon" | "valide"; questions: number };
  reference: { objectifs: Objectifs; domine: boolean };
  solutions: { id: number; objectifs: Objectifs; acces: Record<string, Record<string, string | { mode: string }>> }[];
}

export default function Page() {
  return <Reserve attendue="AUD" famille={useFamille()}><Contenu /></Reserve>;
}

const pct = (v: number) => `${Math.round(v * 1000) / 10} %`;

function Contenu() {
  const q = useAudit<Front>("/api/aud/optimiseur/front");
  const [choix, setChoix] = useState(1);
  const f = q.data;
  const option = useMemo(() => {
    const point = (o: Objectifs, name: string) => ({ name, value: [o.exposition, Math.round(o.couverture * 1000) / 10] });
    return {
      legend: { top: 0 },
      tooltip: { trigger: "item", formatter: "{b}<br/>exposition, couverture : {c}" },
      xAxis: { type: "value", name: "Exposition", nameLocation: "middle", nameGap: 28, scale: true },
      grid: { containLabel: true, left: 28, right: 16, top: 36, bottom: 28 },
      yAxis: { type: "value", name: "Couverture (%)", nameLocation: "middle", nameGap: 36, scale: true },
      series: [
        { name: "Matrices proposées", type: "scatter", data: f?.solutions.map((s) => point(s.objectifs, `Matrice ${s.id}`)) },
        { name: "Matrice actuelle", type: "scatter", symbol: "diamond", symbolSize: 18, data: f ? [point(f.reference.objectifs, "Matrice actuelle")] : [] },
      ],
    };
  }, [f]);
  const solution = f?.solutions.find((s) => s.id === choix);
  const familles = Object.keys(solution?.acces ?? {});
  const groupes = Object.keys(solution?.acces[familles[0]] ?? {});
  return (
    <>
      <Bloc titre="Front de Pareto" sousTitre="Couvrir plus de questions, exposer moins de données. Rien n’est appliqué automatiquement." etat={etatDe(q)}>
        {f && (
          <>
            {f.corpus.statut === "brouillon" && <p><strong>Résultat provisoire :</strong> le corpus de {f.corpus.questions} questions n’est pas encore validé.</p>}
            <p>Matrice actuelle : couverture {pct(f.reference.objectifs.couverture)}, exposition {f.reference.objectifs.exposition}, complexité {f.reference.objectifs.complexite}{f.reference.domine ? " (au moins une proposition fait mieux sur les trois)" : ""}.</p>
            <Graphe option={option} hauteur={320} description="Couverture et exposition des matrices proposées" />
          </>
        )}
      </Bloc>
      {f && solution && (
        <Bloc titre={`Matrice ${solution.id}`} sousTitre={`Couverture ${pct(solution.objectifs.couverture)}, exposition ${solution.objectifs.exposition}, complexité ${solution.objectifs.complexite}`} etat={{ enCours: false }}>
          <div className="filtres">
            <label>Proposition
              <select className="input" value={choix} onChange={(e) => setChoix(Number(e.target.value))}>
                {f.solutions.map((s) => <option key={s.id} value={s.id}>{s.id} : {pct(s.objectifs.couverture)}, exposition {s.objectifs.exposition}</option>)}
              </select>
            </label>
          </div>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr><th>Groupe de données</th>{familles.map((x) => <th key={x}>{x}</th>)}</tr></thead>
              <tbody>
                {groupes.map((g) => (
                  <tr key={g}><td>{g}</td>{familles.map((x) => { const r = solution.acces[x][g]; return <td key={x}>{typeof r === "string" ? r : r?.mode ?? "—"}</td>; })}</tr>
                ))}
              </tbody>
            </table>
          </div>
        </Bloc>
      )}
    </>
  );
}
