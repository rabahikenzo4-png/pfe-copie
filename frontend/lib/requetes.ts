import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Reponse } from "./types";

export interface RequeteSemantique {
  outil: "donnees";
  indicateurs: { nom: string; produit?: string }[];
  dimensions?: string[];
  filtres?: { champ: string; op: string; valeur: string | number | boolean }[];
  limite?: number;
}
export type Ligne = Record<string, string | number | boolean | null>;

/** Les requêtes d'une page partent une à une : la base d'un portable ne les tient pas en parallèle. */
let file: Promise<unknown> = Promise.resolve();
function enFile<T>(tache: () => Promise<T>): Promise<T> {
  const suite = file.then(tache, tache);
  file = suite.catch(() => undefined);
  return suite;
}

export function useRequete(requete: RequeteSemantique, actif = true) {
  const q = useQuery({
    queryKey: ["requete", requete],
    enabled: actif,
    // chaque appel est audité et entre dans l'historique anti-recoupement : on ne le répète pas
    staleTime: 10 * 60_000,
    gcTime: 30 * 60_000,
    refetchOnWindowFocus: false,
    queryFn: () => enFile(() => api<Reponse>("/api/requete", requete)),
  });
  const r = q.data;
  return {
    enCours: q.isPending,
    erreur: q.error?.message ?? (r && r.statut !== "ok" ? r.explication : undefined),
    lignes: r?.statut === "ok" ? (r.lignes ?? []).map((l) => Object.fromEntries(l.map((v, i) => [r.colonnes![i], v])) as Ligne) : undefined,
    masques: r?.groupes_masques ?? 0,
    vide: r?.statut === "ok" && !r.lignes?.length,
  };
}
