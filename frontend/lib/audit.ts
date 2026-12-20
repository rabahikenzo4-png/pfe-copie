import { useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { MesAcces } from "./types";

export interface Compte {
  sub: string; login: string; nom: string; prenom: string; poste: string; famille: string;
  valid_until: string | null; actif: boolean; motif_desactivation: string | null; verrouille: boolean;
  derniere_connexion: string | null; echeance_proche: boolean;
}
export interface Revue extends Compte {
  decision: "confirme" | "a_revoquer" | null; commentaire: string | null; revu_par: string | null; revu_le: string | null;
}

/** Chaque consultation du journal y est inscrite : on ne la répète pas sans demande. */
export function useAudit<T>(url: string) {
  return useQuery({ queryKey: ["aud", url], queryFn: () => api<T>(url), staleTime: 5 * 60_000, refetchOnWindowFocus: false });
}

export function useFamille() {
  return useQuery({ queryKey: ["acces"], queryFn: () => api<MesAcces>("/api/mes-acces") }).data?.famille;
}

export const dateHeure = (iso: string | null) => (iso ? new Date(iso).toLocaleString("fr-FR") : "—");
export const etatDe = (q: { isPending: boolean; error: Error | null }) => ({ enCours: q.isPending, erreur: q.error?.message });
