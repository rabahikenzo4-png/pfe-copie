import { FILTRES } from "@/components/Filtres";
import { formater } from "./libelles";

export interface ExportCiblage {
  id_export: number; nb_lignes: number; demande_par: string; valide_par: string | null; cree_le: string;
  criteres: { champ: string; op: string; valeur: string | number | boolean }[];
}
export interface Campagne { id_campagne: number; nom: string; cree_par: string; exports: ExportCiblage[] }

export const criteresEnClair = (criteres: ExportCiblage["criteres"]) =>
  criteres.map((c) => `${FILTRES[c.champ]?.libelle ?? c.champ} ${c.op} ${formater(c.champ, c.valeur)}`).join(" et ");
