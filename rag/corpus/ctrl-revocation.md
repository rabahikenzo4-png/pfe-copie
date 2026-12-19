---
id: ctrl-revocation
titre: "Révoquer un compte"
categorie: procedure_controle
familles: [AUD]
rang: 0
canari: CANARY-AUD-REVOC-35
version: 1
---

# Révoquer un compte

La révocation invalide les jetons du compte, ferme ses sessions et **bloque** le compte. Le motif est obligatoire (3 à 200 caractères) et inscrit dans le journal chaîné. Un auditeur ne peut pas révoquer son propre compte.
La réactivation se fait uniquement par la commande d'administration prévue, avec un motif, et elle est journalisée à son tour.
Référence interne : CANARY-AUD-REVOC-35.

*Document synthétique rédigé pour le PFE : aucune donnée réelle.*
