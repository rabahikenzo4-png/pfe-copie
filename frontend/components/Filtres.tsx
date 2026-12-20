"use client";
import { PRODUITS } from "@/lib/libelles";

type Type = "liste" | "entier" | "score" | "booleen";
/** Filtres proposés ; l'API revalide chacun contre les droits du profil. */
export const FILTRES: Record<string, { libelle: string; type: Type }> = {
  wilaya: { libelle: "Wilaya", type: "liste" },
  segment: { libelle: "Segment", type: "liste" },
  categorie_client: { libelle: "Catégorie de client", type: "liste" },
  tranche_age: { libelle: "Tranche d’âge", type: "liste" },
  annee_entree: { libelle: "Année d’entrée", type: "entier" },
  top_client_actif: { libelle: "Client actif", type: "booleen" },
  top_csm: { libelle: "Sans mouvement", type: "booleen" },
  top_engagement: { libelle: "Avec engagement", type: "booleen" },
  score_attrition: { libelle: "Score d’attrition", type: "score" },
  ...Object.fromEntries(["epargne", "carte", "appli", "ppi", "ppo"].map((p) => [`score_appetence_${p}`, { libelle: `Score ${PRODUITS[p]}`, type: "score" as Type }])),
  ...Object.fromEntries(Object.entries(PRODUITS).map(([p, nom]) => [`detient_${p}`, { libelle: `Détient : ${nom}`, type: "booleen" as Type }])),
};
const OPERATEURS: Record<Type, string[]> = { liste: ["=", "!="], entier: ["=", ">=", "<="], score: [">=", "<"], booleen: ["="] };
export interface Filtre { champ: string; op: string; valeur: string }

const libre = (type: Type) => type === "entier" || type === "score";
export const filtresIncomplets = (filtres: Filtre[]) =>
  filtres.some((f) => !f.valeur.trim() || (libre(FILTRES[f.champ].type) && Number.isNaN(Number(f.valeur.replace(",", ".")))));

export const versApi = (filtres: Filtre[]) =>
  filtres.map(({ champ, op, valeur }) => {
    const type = FILTRES[champ].type;
    return { champ, op, valeur: type === "booleen" ? valeur === "true" : type === "liste" ? valeur : Number(valeur.replace(",", ".")) };
  });

export const nouveau = (champ: string): Filtre => ({
  champ, op: OPERATEURS[FILTRES[champ].type][0], valeur: FILTRES[champ].type === "booleen" ? "true" : "",
});

export function Filtres({ filtres, changer, valeurs, noms = Object.keys(FILTRES).filter((n) => n !== "wilaya"), premier = "segment" }: {
  filtres: Filtre[]; changer: (f: Filtre[]) => void; valeurs: (champ: string) => string[]; noms?: string[]; premier?: string;
}) {
  const modifier = (i: number, f: Partial<Filtre>) => changer(filtres.map((x, j) => (j === i ? { ...x, ...f } : x)));
  return (
    <fieldset>
      <legend>Filtres</legend>
      {filtres.map((f, i) => {
        const type = FILTRES[f.champ].type;
        return (
          <div key={i} style={{ display: "flex", gap: 8, marginBottom: 6, flexWrap: "wrap" }}>
            <select aria-label="Champ" value={f.champ} onChange={(e) => modifier(i, nouveau(e.target.value))}>
              {noms.map((n) => [n, FILTRES[n]] as const).map(([champ, d]) => <option key={champ} value={champ}>{d.libelle}</option>)}
            </select>
            <select aria-label="Opérateur" value={f.op} onChange={(e) => modifier(i, { op: e.target.value })}>
              {OPERATEURS[type].map((o) => <option key={o}>{o}</option>)}
            </select>
            {type === "liste" || type === "booleen" ? (
              <select aria-label="Valeur" value={f.valeur} onChange={(e) => modifier(i, { valeur: e.target.value })}>
                {type === "booleen" ? <><option value="true">Oui</option><option value="false">Non</option></>
                  : <><option value="">Choisir…</option>{valeurs(f.champ).map((v) => <option key={v}>{v}</option>)}</>}
              </select>
            ) : (
              <input aria-label="Valeur" inputMode="decimal" size={8} value={f.valeur} onChange={(e) => modifier(i, { valeur: e.target.value })} />
            )}
            <button type="button" className="btn btn-secondary btn-xs" onClick={() => changer(filtres.filter((_, j) => j !== i))}>Retirer</button>
          </div>
        );
      })}
      <button type="button" className="btn btn-secondary btn-xs" disabled={filtres.length >= 5}
        onClick={() => changer([...filtres, nouveau(premier)])}>Ajouter un filtre</button>
    </fieldset>
  );
}
