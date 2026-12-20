import type { Famille, MesAcces } from "./types";

export const FAMILLES: Record<Famille, { court: string; libelle: string }> = {
  DIR: { court: "Pilotage", libelle: "Direction et Pilotage" },
  MKT: { court: "Marketing", libelle: "Marketing et Fidélisation" },
  PRD: { court: "Produits", libelle: "Produits et Digital" },
  DAT: { court: "Data", libelle: "Études et Data" },
  AUD: { court: "Audit", libelle: "Conformité et Audit" },
};

/** Libellés de policy/matrice.yaml, pour le sélecteur de démonstration (avant connexion). */
export const POSTES: Record<string, string> = {
  DIR_RETAIL: "Directeur Retail", DIR_MARKETING: "Directeur Marketing",
  CONTROLEUR_GESTION_COM: "Contrôleur de gestion commerciale",
  RESP_ANIMATION_COM: "Responsable animation commerciale",
  RESP_CRM: "Responsable CRM", CHARGE_CAMPAGNES: "Chargé de campagnes",
  RESP_SEGMENTATION: "Responsable segmentation", RESP_RETENTION: "Responsable rétention",
  CDP_EPARGNE: "Chef de produit Épargne", CDP_PPI: "Chef de produit Crédit PPI",
  CDP_PPO: "Chef de produit Crédit PPO", CDP_MOTO: "Chef de produit Crédit moto",
  CDP_LOCATION: "Chef de produit Location", CDP_CARTE: "Chef de produit Carte",
  CDP_PACK: "Chef de produit Pack", RESP_DIGITAL: "Responsable banque digitale",
  DATA_ANALYST: "Data analyst", CHARGE_ETUDES_MKT: "Chargé d'études marketing",
  DPO: "Délégué à la protection des données", RESP_CONFORMITE: "Responsable conformité",
  RSSI: "Responsable de la sécurité des SI",
};

export const MOTIFS: Record<string, string> = {
  rbac: "Droit de votre famille", abac: "Attribut de votre poste", mls: "Niveau de sensibilité",
  ucon: "Contrat expiré", sod: "Séparation des tâches", k_anonymat: "Groupe trop petit",
  inference: "Recoupement entre questions", finalite: "But non déclaré",
  hors_perimetre: "Hors périmètre",
};

export const PRODUITS: Record<string, string> = {
  cheque_115: "Compte chèque", devise_122: "Compte devise", ccp_128: "Compte CCP", pack: "Pack", epargne: "Épargne",
  carte: "Carte", appli: "Application mobile", ppi: "Crédit immobilier", ppo: "Crédit consommation", moto: "Crédit moto", location: "Location",
};

export const dateFr = (iso: string) => new Date(iso).toLocaleDateString("fr-FR");

export function libelleColonne(cle: string, acces?: MesAcces): string {
  const dimension = acces?.dimensions.find((d) => d.nom === cle);
  if (dimension) return dimension.libelle;
  const ind = acces?.indicateurs.find((i) => cle === i.nom || cle.startsWith(`${i.nom}_`));
  if (!ind) return cle;
  const produit = cle.slice(ind.nom.length + 1);
  return produit ? `${ind.libelle} (${produit})` : ind.libelle;
}

const nombre = new Intl.NumberFormat("fr-FR", { maximumFractionDigits: 2 });
export function formater(cle: string, v: string | number | boolean | null): string {
  if (v === null) return "—";
  if (typeof v === "boolean") return v ? "Oui" : "Non";
  // dates et mois ISO rendus par l’API : jj/mm/aaaa et mm/aaaa
  if (typeof v === "string" && /^\d{4}-\d{2}(-\d{2})?$/.test(v)) return v.split("-").reverse().join("/");
  if (typeof v !== "number") return v;
  if (cle.startsWith("taux_") || cle.startsWith("part_"))
    return `${(v * 100).toLocaleString("fr-FR", { maximumFractionDigits: 1 })} %`;
  if (cle.startsWith("debit_") || cle.startsWith("credit_"))
    return `${v.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} DA`;
  if (cle === "annee_entree" || cle === "age") return String(v);
  return nombre.format(v);
}
