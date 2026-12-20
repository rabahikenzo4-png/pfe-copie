"use client";
import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Bloc, Graphe, Reserve } from "@/components/Blocs";
import { api } from "@/lib/api";
import { Filtre, Filtres, filtresIncomplets, versApi } from "@/components/Filtres";
import { formater, libelleColonne, PRODUITS } from "@/lib/libelles";
import { Ligne, RequeteSemantique, useRequete } from "@/lib/requetes";
import type { MesAcces, Moi } from "@/lib/types";

const PROFILS = ["tranche_age", "annee_entree", "segment", "categorie_client"];

interface Saisie { indicateurs: string[]; produit: string; dimensions: string[]; filtres: Filtre[] }
interface Enregistree { nom: string; saisie: Saisie }
const VIDE: Saisie = { indicateurs: ["nb_clients"], produit: "epargne", dimensions: ["segment"], filtres: [] };

export default function Etudes() {
  const { data: a } = useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") });
  const { data: m } = useQuery({ queryKey: ["moi"], queryFn: () => api<Moi>("/api/moi") });
  return <Reserve attendue="DAT" famille={a?.famille}>{a && m && <Contenu acces={a} sub={m.sub} />}</Reserve>;
}

const useProfil = (dimension: string) =>
  useRequete({ outil: "donnees", indicateurs: [{ nom: "nb_clients" }], dimensions: [dimension], limite: 100 });

function Contenu({ acces, sub }: { acces: MesAcces; sub: string }) {
  const profils = [useProfil(PROFILS[0]), useProfil(PROFILS[1]), useProfil(PROFILS[2]), useProfil(PROFILS[3])];
  // les valeurs proposées dans les filtres sont celles que le profilage a rendues
  const valeurs = (champ: string) => (profils[PROFILS.indexOf(champ)]?.lignes ?? []).map((l) => String(l[champ])).sort();
  return (
    <>
      <div className="page-outils">
        <p>Résultats agrégés sur données synthétiques · aucun résultat sur moins de {acces.k} clients · aucun export</p>
      </div>
      <Explorateur acces={acces} sub={sub} valeurs={valeurs} />
      {PROFILS.map((dimension, i) => <Profil key={dimension} dimension={dimension} acces={acces} etat={profils[i]} />)}
    </>
  );
}

function Profil({ dimension, acces, etat }: { dimension: string; acces: MesAcces; etat: ReturnType<typeof useProfil> }) {
  const titre = libelleColonne(dimension, acces);
  const signature = JSON.stringify(etat.lignes ?? []);
  const option = useMemo(() => {
    const lignes = (JSON.parse(signature) as Ligne[]).sort((x, y) => String(x[dimension]).localeCompare(String(y[dimension]), "fr", { numeric: true }));
    return {
      xAxis: { type: "category", data: lignes.map((l) => String(l[dimension])), axisLabel: { interval: dimension === "annee_entree" ? "auto" : 0 } },
      yAxis: { type: "value" },
      series: [{ name: "Clients", type: "bar", data: lignes.map((l) => l.nb_clients) }],
    };
  }, [signature, dimension]);
  return (
    <Bloc titre={`Profil : ${titre}`} etat={etat}>
      <Graphe option={option} hauteur={220} description={`Nombre de clients par ${titre}`} />
    </Bloc>
  );
}

function construire(s: Saisie, acces: MesAcces): RequeteSemantique {
  return {
    outil: "donnees",
    indicateurs: s.indicateurs.map((nom) => (acces.indicateurs.find((i) => i.nom === nom)?.produits.length ? { nom, produit: s.produit } : { nom })),
    dimensions: s.dimensions,
    limite: 100,
    filtres: versApi(s.filtres),
  };
}

function Explorateur({ acces, sub, valeurs }: { acces: MesAcces; sub: string; valeurs: (champ: string) => string[] }) {
  const [saisie, setSaisie] = useState<Saisie>(VIDE);
  const [lancee, setLancee] = useState<RequeteSemantique | null>(null);
  const [nom, setNom] = useState("");
  const [enregistrees, setEnregistrees] = useState<Enregistree[]>([]);
  const cle = `sga-requetes:${sub}`; // la définition seulement, jamais un résultat
  useEffect(() => {
    try { setEnregistrees(JSON.parse(localStorage.getItem(cle) ?? "[]")); } catch { setEnregistrees([]); }
  }, [cle]);
  const garder = (liste: Enregistree[]) => { setEnregistrees(liste); localStorage.setItem(cle, JSON.stringify(liste)); };

  const resultat = useRequete(lancee ?? construire(VIDE, acces), lancee !== null);
  const produits = acces.indicateurs.find((i) => i.nom === "taux_detention")?.produits ?? [];
  const incomplete = !saisie.indicateurs.length || filtresIncomplets(saisie.filtres);
  const basculer = (liste: string[], v: string) => (liste.includes(v) ? liste.filter((x) => x !== v) : [...liste, v]);
  const colonnes = Object.keys(resultat.lignes?.[0] ?? {});

  return (
    <Bloc titre="Explorateur" sousTitre="Jusqu’à 4 indicateurs, 3 axes et 5 filtres" etat={{ enCours: false }}>
      <fieldset>
        <legend>Indicateurs</legend>
        {acces.indicateurs.map((i) => (
          <label key={i.nom} style={{ marginRight: 12, display: "inline-block" }}>
            <input type="checkbox" checked={saisie.indicateurs.includes(i.nom)} disabled={!saisie.indicateurs.includes(i.nom) && saisie.indicateurs.length >= 4}
              onChange={() => setSaisie({ ...saisie, indicateurs: basculer(saisie.indicateurs, i.nom) })} /> {i.libelle}
          </label>
        ))}
        <label style={{ display: "block" }}>Produit (pour les indicateurs qui en demandent un){" "}
          <select value={saisie.produit} onChange={(e) => setSaisie({ ...saisie, produit: e.target.value })}>
            {produits.map((p) => <option key={p} value={p}>{PRODUITS[p] ?? p}</option>)}
          </select>
        </label>
      </fieldset>
      <fieldset>
        <legend>Axes</legend>
        {acces.dimensions.map((d) => (
          <label key={d.nom} style={{ marginRight: 12, display: "inline-block" }}>
            <input type="checkbox" checked={saisie.dimensions.includes(d.nom)} disabled={!saisie.dimensions.includes(d.nom) && saisie.dimensions.length >= 3}
              onChange={() => setSaisie({ ...saisie, dimensions: basculer(saisie.dimensions, d.nom) })} /> {d.libelle}
          </label>
        ))}
      </fieldset>
      <Filtres filtres={saisie.filtres} changer={(filtres) => setSaisie({ ...saisie, filtres })} valeurs={valeurs} />

      <div style={{ display: "flex", gap: 8, flexWrap: "wrap", margin: "10px 0" }}>
        <button type="button" className="btn btn-secondary btn-sm" disabled={incomplete} onClick={() => setLancee(construire(saisie, acces))}>Lancer</button>
        <input aria-label="Nom de la requête" placeholder="Nom de la requête" maxLength={60} value={nom} onChange={(e) => setNom(e.target.value)} />
        <button type="button" className="btn btn-secondary btn-sm" disabled={incomplete || !nom.trim()}
          onClick={() => { garder([...enregistrees.filter((r) => r.nom !== nom.trim()), { nom: nom.trim(), saisie }]); setNom(""); }}>Enregistrer</button>
      </div>
      {enregistrees.length > 0 && (
        <p>Requêtes enregistrées dans ce navigateur :{" "}
          {enregistrees.map((r) => (
            <span key={r.nom} style={{ marginRight: 12, display: "inline-block" }}>
              <button type="button" className="btn btn-secondary btn-xs" onClick={() => setSaisie(r.saisie)}>{r.nom}</button>
              <button type="button" className="btn btn-secondary btn-xs" aria-label={`Supprimer ${r.nom}`} onClick={() => garder(enregistrees.filter((x) => x.nom !== r.nom))}>×</button>
            </span>
          ))}
        </p>
      )}

      {lancee && (resultat.erreur ? <p role="alert">{resultat.erreur}</p> : resultat.enCours ? <p aria-busy="true">Chargement…</p> : (
        <>
          <div className="table-wrap">
            <table className="data-table">
              <thead><tr>{colonnes.map((c) => <th key={c}>{libelleColonne(c, acces)}</th>)}</tr></thead>
              <tbody>
                {resultat.lignes?.map((l, i) => <tr key={i}>{colonnes.map((c) => <td key={c} className="num">{formater(c, l[c])}</td>)}</tr>)}
              </tbody>
            </table>
          </div>
          {!resultat.lignes?.length && <p>Aucun résultat.</p>}
          {!!resultat.masques && <p className="msg-footer-meta">{resultat.masques} groupe(s) trop petit(s) masqué(s)</p>}
        </>
      ))}
    </Bloc>
  );
}
