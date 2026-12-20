export type Famille = "DIR" | "MKT" | "PRD" | "DAT" | "AUD";

export interface Moi {
  sub: string; login: string; nom: string; prenom: string; famille: Famille;
  poste: string; produit: string | null; valid_until: string | null;
}
export interface Groupe {
  groupe: string; libelle: string; sensibilite: "Faible" | "Moyenne" | "Restreinte" | "Sensible";
  mode: string; export: boolean; explication: string; colonnes: string[];
}
export interface MesAcces {
  famille: Famille; famille_libelle: string; poste_libelle: string; produit: string | null;
  habilitation: number; finalites: string[]; k: number; valid_until: string | null;
  groupes: Groupe[];
  indicateurs: { nom: string; libelle: string; produits: string[] }[];
  dimensions: { nom: string; libelle: string }[];
}
export interface Question {
  audit_seq: number; date: string; question: string; statut: "ok" | "refus" | "erreur";
  motif: string | null;
}
export interface Reponse {
  statut: "ok" | "refus" | "erreur";
  outil?: "donnees" | "document";
  synthese?: string;
  colonnes?: string[];
  lignes?: (string | number | boolean | null)[][];
  groupes_masques?: number;
  graphique?: { type: string; option_echarts: object } | null;
  equivalences?: { de: string; vers: string; raison: string }[];
  extraits?: { document: string; titre: string; categorie: string; texte: string }[];
  motif?: string;
  explication?: string;
  reference?: { document: string; titre: string; texte: string };
  audit_seq: number;
}
