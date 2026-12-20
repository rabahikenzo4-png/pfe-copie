"use client";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Bloc, ReserveDirection } from "@/components/Blocs";
import { api } from "@/lib/api";
import { formater } from "@/lib/libelles";
import { Ligne, useRequete } from "@/lib/requetes";
import type { MesAcces } from "@/lib/types";
import { CONTOUR, WILAYAS } from "@/lib/wilayas";

const COLONNES = [
  { cle: "nb_clients", libelle: "Clients" },
  { cle: "part_actifs", libelle: "Actifs" },
  { cle: "score_attrition_moyen", libelle: "Attrition" },
  { cle: "taux_detention_appli", libelle: "Application" },
];
const point = ([lon, lat]: [number, number]) => [(lon + 9) * 26 + 6, (37.4 - lat) * 30 + 6] as const;

export default function Carte() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  return <ReserveDirection famille={a?.famille}>{a && <Contenu />}</ReserveDirection>;
}

function Contenu() {
  const [choix, setChoix] = useState("Alger");
  const q = useRequete({
    outil: "donnees", dimensions: ["wilaya"], limite: 100,
    indicateurs: [{ nom: "nb_clients" }, { nom: "part_actifs" }, { nom: "score_attrition_moyen" }, { nom: "taux_detention", produit: "appli" }],
  });
  const lignes: Ligne[] = [...(q.lignes ?? [])].sort((x, y) => Number(y.nb_clients) - Number(x.nb_clients));
  const maximum = Number(lignes[0]?.nb_clients ?? 1);
  const choisie = lignes.find((l) => l.wilaya === choix);
  return (
    <div className="grid-map">
      <Bloc titre="Clients par wilaya" sousTitre="Carte schématique : la taille du point suit le nombre de clients" etat={q}>
        <svg className="algeria-map-svg" viewBox="0 0 560 570" style={{ maxHeight: 520 }} role="group" aria-label="Carte schématique des clients par wilaya">
          <polygon points={CONTOUR.map((c) => point(c).join(",")).join(" ")} fill="#EEF2F4" stroke="#B7C4CC" strokeWidth="1.4" />
          {[...lignes].sort((x) => (x.wilaya === choix ? 1 : -1)).map((l) => {
            const nom = String(l.wilaya), position = WILAYAS[nom];
            if (!position) return null;
            const [x, y] = point(position), part = Number(l.nb_clients) / maximum;
            return (
              <circle key={nom} className="wilaya-node" cx={x} cy={y} r={4 + 12 * Math.sqrt(part)} role="button" tabIndex={0}
                aria-pressed={nom === choix} aria-label={`${nom} : ${formater("nb_clients", l.nb_clients)} clients`}
                fill={nom === choix ? "#E9041E" : "#245766"} fillOpacity="0.8" stroke="#fff" strokeWidth="1"
                onClick={() => setChoix(nom)} onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && (e.preventDefault(), setChoix(nom))}>
                <title>{nom}</title>
              </circle>
            );
          })}
          {[...new Set(["Oran", "Constantine", "Ouargla", "Tamanrasset", choix])].map((nom) => {
            if (!WILAYAS[nom]) return null;
            const [x, y] = point(WILAYAS[nom]);
            return <text key={nom} x={x} y={y + 24} textAnchor="middle" fontSize="13" fontWeight="600" fill="#1F262E" stroke="#fff" strokeWidth="3" paintOrder="stroke" pointerEvents="none">{nom}</text>;
          })}
        </svg>
      </Bloc>
      <Bloc titre={choix} sousTitre="Wilaya sélectionnée" etat={q}>
        {choisie && (
          <div className="kpi-grid">
            {COLONNES.map((c) => (
              <div key={c.cle} className="kpi-card"><span className="kpi-label">{c.libelle}</span><span className="kpi-value num">{formater(c.cle, choisie[c.cle])}</span></div>
            ))}
          </div>
        )}
        <div className="table-wrap" style={{ maxHeight: 420, overflow: "auto", marginTop: 14 }}>
          <table className="data-table">
            <thead><tr><th>Wilaya</th>{COLONNES.map((c) => <th key={c.cle}>{c.libelle}</th>)}</tr></thead>
            <tbody>
              {lignes.map((l) => (
                <tr key={String(l.wilaya)} className={l.wilaya === choix ? "ligne-choisie" : undefined}>
                  <td><button type="button" className="lien-ligne" onClick={() => setChoix(String(l.wilaya))}>{l.wilaya}</button></td>
                  {COLONNES.map((c) => <td key={c.cle} className="num">{formater(c.cle, l[c.cle])}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Bloc>
    </div>
  );
}
