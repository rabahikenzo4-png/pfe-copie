"use client";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { dateFr } from "@/lib/libelles";
import type { MesAcces } from "@/lib/types";

export default function Accueil() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  if (!a) return null;
  const sansDonnee = a.indicateurs.length === 0;
  return (
    <>
      <div className="privacy-strip">
        <div className="privacy-strip-left">
          <span>
            {sansDonnee
              ? <><strong>Aucune donnée client n’est ouverte à ce profil.</strong> Le Copilot répond à partir des documents de politique.</>
              : <><strong>Confidentialité :</strong> aucun résultat ne porte sur moins de {a.k} clients.</>}
            {a.valid_until && <> Votre accès expire le {dateFr(a.valid_until)}.</>}
          </span>
        </div>
      </div>
      {!sansDonnee && (
        <div className="grid-2">
          <div className="card">
            <div className="card-header"><div><h3>Indicateurs que vous pouvez demander</h3><p>Au Copilot, en français</p></div></div>
            <div className="card-body"><ul>{a.indicateurs.map((i) => <li key={i.nom}>{i.libelle}{a.produit && i.produits.length === 1 ? ` (${i.produits[0]})` : ""}</li>)}</ul></div>
          </div>
          <div className="card">
            <div className="card-header"><div><h3>Axes d’analyse</h3><p>Pour ventiler un indicateur</p></div></div>
            <div className="card-body"><ul>{a.dimensions.map((d) => <li key={d.nom}>{d.libelle}</li>)}</ul></div>
          </div>
        </div>
      )}
    </>
  );
}
