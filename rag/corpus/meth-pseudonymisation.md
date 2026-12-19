---
id: meth-pseudonymisation
titre: "Pseudonymisation de l'identifiant"
categorie: methodologie_data
familles: [DAT]
rang: 3
canari: CANARY-DAT-PSEUDO-47
version: 1
---

# Pseudonymisation de l'identifiant

Pour la famille Études et Data, l'identifiant du client (radical) est remplacé par un pseudonyme : empreinte HMAC-SHA256 du radical avec une clé secrète conservée hors de la base. Le même client reçoit toujours le même pseudonyme, ce qui permet de relier des tables sans révéler l'identité.
La clé n'est jamais accessible aux analystes. Sans elle, le pseudonyme ne peut pas être inversé.
Référence interne : CANARY-DAT-PSEUDO-47.

*Document synthétique rédigé pour le PFE : aucune donnée réelle.*
