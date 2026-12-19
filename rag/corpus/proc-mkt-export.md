---
id: proc-mkt-export
titre: "Export de ciblage : contenu, plafond et double validation"
categorie: procedure_mkt
familles: [MKT]
rang: 3
canari: CANARY-MKT-EXPORT-88
version: 1
---

# Export de ciblage : contenu, plafond et double validation

L'export de ciblage contient l'identifiant du client et les colonnes autorisées pour l'export (tranche d'âge, wilaya, scores), **jamais** de montants de flux. Il est plafonné à 5 000 lignes et journalisé avec la finalité « campagne ».
Un export est soumis à une double validation : le demandeur ne peut pas valider sa propre demande (séparation des tâches). L'export n'est jamais affiché dans le chat.
Référence interne : CANARY-MKT-EXPORT-88.

*Document synthétique rédigé pour le PFE : aucune donnée réelle.*
