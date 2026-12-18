-- P6.4 : droits de lecture du nouveau pipeline (ADR 0014, mise en œuvre P6).
-- Le compilateur lit core.* et ref.* avec de vraies jointures (jamais la vue copilot.client_360, qui reste
-- pour les tableaux de bord). Deux rôles en ont besoin : sga_app_reader (résultat) et sga_inference
-- (groupes de l'anti-inférence : mêmes jointures que le résultat).
-- Le radical (core.client_identite) n'est JAMAIS accordé : seules la fonction HMAC et l'export finalisé y
-- accèdent. Aucun droit d'écriture.

GRANT USAGE ON SCHEMA core, ref TO sga_app_reader, sga_inference;
GRANT SELECT ON
    core.client, core.client_produit, core.client_score, core.mouvement_mensuel,
    ref.wilaya, ref.agence, ref.segment, ref.categorie_client, ref.produit, ref.modele_score
TO sga_app_reader, sga_inference;
REVOKE ALL ON core.client_identite FROM sga_app_reader, sga_inference;
