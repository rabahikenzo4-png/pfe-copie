# DESIGN.md : brief pour l'interface du Copilot Business Sécurisé

Document destiné à un designer. Il décrit le projet, la société, les utilisateurs, les écrans, les données,
les états et les attentes visuelles. Aucune connaissance technique n'est nécessaire pour le lire.

---

## 1. En une phrase

Un outil interne pour le siège de Société Générale Algérie : les collaborateurs consultent des indicateurs sur
les clients et posent leurs questions en français à un assistant (le « Copilot »), qui **ne montre à chacun
que ce qu'il a le droit de voir**.

C'est un projet de fin d'études. **Toutes les données sont synthétiques** (50 000 clients fictifs).

## 2. La société

Informations relevées sur le [site officiel](https://particuliers.societegenerale.dz/fr/nous-connaitre/presentation-societe-generale-algerie/)
en décembre 2026.

- Société Générale Algérie, filiale à 100 % du Groupe Société Générale, installée en Algérie depuis 2000.
- 104 agences dans 33 wilayas, dont 12 centres d'affaires pour les entreprises.
- Plus de 290 000 clients : particuliers, professionnels, entreprises.
- Plus de 1 700 collaborateurs.

**Périmètre de l'outil** : le siège seulement, département Retail et Marketing, plus la fonction Conformité et
Audit. **Les agences ne l'utilisent pas.** La wilaya et l'agence servent à analyser, pas à limiter les accès.

## 3. Le problème à résoudre

- Les équipes veulent des réponses rapides sur leur clientèle sans écrire de requêtes.
- Les données bancaires sont sensibles : tout le monde ne doit pas tout voir.
- L'assistant traduit la question ; **il ne décide jamais des droits**. Ce sont des règles fixes qui décident.
- Tout est tracé dans un journal d'audit infalsifiable.
- Rien ne sort de l'infrastructure de la banque (pas d'IA dans le cloud).

**Ce que le design doit faire sentir : confiance, maîtrise, clarté.** La protection des données est visible et
compréhensible, sans être anxiogène.

## 4. Les axes du projet

| Axe | Ce que c'est | Ce que l'utilisateur en voit |
|---|---|---|
| Copilot en français | Une question devient un résultat chiffré, un graphique ou des extraits de documents | Panneau de conversation |
| Droits d'accès | Selon la famille métier, le poste, la fin de contrat et le but de la demande | Page « Mes accès », refus expliqués |
| Confidentialité | Aucun résultat sur moins de 15 clients ; recoupements bloqués | « 3 groupes masqués », refus |
| Audit | Chaque action est journalisée et vérifiable | Pages Conformité |
| Documents métier | Politiques, définitions, fiches produits citées telles quelles | Extraits sourcés |
| Optimisation des droits | Un calcul hors ligne propose des matrices d'accès à comparer | Graphique pour la Conformité |

## 5. Les utilisateurs

Chaque compte a **un seul poste**, qui appartient à **une famille**. L'interface change selon la famille.

| Famille | Postes | Question typique | Ce qu'elle voit |
|---|---|---|---|
| **Direction et Pilotage** (DIR) | Directeur Retail, Directeur Marketing, contrôleur de gestion commerciale, responsable animation commerciale | « Comment évolue l'activité par wilaya ? » | Des totaux et des moyennes seulement |
| **Marketing et Fidélisation** (MKT) | Responsable CRM, chargé de campagnes, responsable segmentation, responsable rétention | « Qui cibler pour la campagne épargne ? » | Des totaux, plus des listes exportables avec double validation |
| **Produits et Digital** (PRD) | Chefs de produit (épargne, crédit PPI, crédit PPO, moto, location, carte, pack), responsable banque digitale | « Quel potentiel pour mon produit ? » | Des totaux ; le score d'appétence de son produit seulement |
| **Études et Data** (DAT) | Data analyst, chargé d'études marketing | « Quelle distribution par profil ? » | Des lignes détaillées anonymisées, sans export |
| **Conformité et Audit** (AUD) | DPO, responsable conformité, RSSI | « Qui a demandé quoi ? Faut-il couper un accès ? » | Le journal et les comptes, **jamais de données clients** |

Langue de l'interface : **français**. Usage principal : ordinateur de bureau.

## 6. Les écrans

### 6.1 Commun à toutes les familles

1. **Connexion** : identifiant et mot de passe. En démonstration seulement, un sélecteur de profils avec un
   bandeau « Mode démonstration » toujours visible.
2. **Accueil** adapté à la famille et au poste.
3. **Copilot** : panneau latéral présent sur chaque page, qui connaît la page en cours.
4. **Mes accès** : ce que je peux voir, à quel niveau de détail et pourquoi.
5. **Mes questions** : historique, favoris, relancer.
6. **Pourquoi ce refus ?** : explication et extrait de la règle concernée.
7. **État du moteur** : discret (distant, local, simulateur, indisponible).

### 6.2 Par famille

| Famille | Pages |
|---|---|
| DIR | Tableau de bord (clients actifs, risque de départ, équipement, digitalisation, évolution sur 3 mois) ; carte de l'Algérie par wilaya ; comparatif par segment et catégorie ; flux mensuels ; export PDF |
| MKT | Constructeur de segments (filtres, nombre de clients en direct) ; ciblage de campagne (aperçu, export, validation par un second membre) ; suivi des campagnes ; vue rétention |
| PRD | Fiche de mon produit (détention par segment et wilaya) ; potentiel ; ventes croisées (carte de chaleur) ; répartition des scores |
| DAT | Explorateur de données anonymisées (tableau filtrable) ; profilage des distributions ; requêtes enregistrées. **Aucun bouton d'export** |
| AUD | Journal filtrable et vérification de son intégrité ; refus par motif ; alertes de recoupement ; exports à contrôler ; comptes et révocation ; revue trimestrielle des accès ; comparaison des matrices d'accès (nuage de solutions) |

**Ordre de réalisation** : socle commun, DIR, AUD, PRD, DAT, puis MKT. Commencer les maquettes par
**Connexion, tableau de bord DIR, Copilot, refus**.

## 7. Parcours à soigner

1. **Poser une question** : saisie, attente (quelques secondes), résultat (phrase de synthèse, graphique,
   tableau), mention des groupes masqués, référence d'audit.
2. **Être refusé** : motif en langage clair, bouton « Pourquoi ? », extrait de la règle. Aucun jargon.
3. **Question sur un document** (« Que veut dire taux de détention ? ») : jusqu'à 4 extraits avec titre et source.
4. **Exporter une campagne** (MKT) : nom de campagne, but déclaré, aperçu agrégé, demande, validation par une
   autre personne, téléchargement. L'auteur ne peut pas valider sa propre demande.
5. **Révoquer un accès** (AUD) : choisir le compte, saisir un motif (3 à 200 caractères), confirmer. L'effet est
   immédiat. On ne peut pas agir sur son propre compte.

## 8. Les données à afficher

**Indicateurs** : nombre de clients ; taux de détention et nombre de détenteurs d'un produit ; score d'attrition
(risque de départ) moyen ; score d'appétence moyen ; part de clients actifs, sans mouvement, avec engagement ;
débit et crédit mensuels moyens ; nombre moyen de débits et de crédits.

**Axes d'analyse** : wilaya, agence, segment, catégorie de client, âge ou tranche d'âge, année d'entrée en
relation, mois.

**Produits** : épargne, carte, application mobile, crédit PPI (immobilier), crédit PPO (consommation), crédit
moto, location, pack, comptes (chèque, devise, CCP).

**Graphiques** : barres, courbes, secteurs (100 points au plus) ; carte par wilaya ; carte de chaleur ; tableaux.

**Sensibilité des colonnes**, à signaler sobrement et toujours avec un mot : Faible, Moyenne, Restreinte, Sensible.

**Formats** : montants en dinars `1 234 567,00 DA`, dates `jj/mm/aaaa`, pourcentages `42,3 %`.

## 9. Les états à dessiner

| État | Message ou contenu |
|---|---|
| Chargement | Attente du Copilot (peut durer quelques secondes) |
| Résultat vide | Aucune donnée pour ces filtres |
| Groupes masqués | « 3 groupes de moins de 15 clients masqués » |
| Refus | Motif : droit du profil, attribut du poste, niveau de sensibilité, contrat expiré, séparation des tâches, groupe trop petit, recoupement, but non déclaré, hors périmètre |
| Erreur technique | Message neutre, sans détail interne |
| Moteur indisponible | Le Copilot l'annonce tout de suite ; les tableaux de bord continuent de fonctionner |
| Trop de questions | Limite de 10 par minute, avec le temps à attendre |
| Aucun document pertinent | Une réponse normale, pas un refus |
| Connexion refusée | Un seul message, quelle que soit la cause |
| Session expirée ou accès révoqué | Retour à la connexion |

Un **refus** (la règle a fonctionné) ne doit pas ressembler à une **panne**.

## 10. Direction artistique

### 10.1 Attentes exprimées
- **Épuré, professionnel, corporate.** Pas scolaire, pas « modèle tout fait ».
- Inspiré de **l'architecture du siège** et des **couleurs SGA**.
- Page de connexion en deux parties (visuel à gauche, formulaire à droite) : **l'idée plaît**.
- Le visuel de gauche doit être **réaliste et fidèle au bâtiment**.

### 10.2 Déjà essayé et rejeté
Deux maquettes ont été refusées (`archive/maquettes/p9_maquette.html` garde la seconde, à ne pas reprendre) :
- un motif de lames plates sur fond bleu : trop abstrait et scolaire ;
- un dessin vectoriel du bâtiment avec des écrans très dépouillés : jugé **moins bon encore**.

Piste à explorer : une **vraie photographie** ou un **rendu de qualité photo** du siège, à la place d'un dessin.

### 10.3 Le siège (Alger)
Source : [fiche du projet par enia architectes](https://www.enia.fr/fr/projet/societe-generale-algerie).

- Plus de 19 000 m² : bureaux, centre d'affaires, agence, restaurant d'entreprise.
- Une tour à la forme sculptée, en deux volumes séparés par une fente verticale, sur un socle en porte-à-faux.
- **Double peau en béton fibré blanc** formant brise-soleil : fines lames verticales, plus ou moins denses
  selon les étages et les orientations.
- Vitrages bleu-vert, rez-de-chaussée vitré et chaleureux, colonnes blanches, palmiers.
- Intérieur : blanc, bois clair, grands volumes lumineux.
- Certification HQE niveau excellent, la première en Algérie.

### 10.4 Références visuelles
- [Photos des architectes](https://www.enia.fr/fr/projet/societe-generale-algerie)
- [Recherche d'images du siège](https://www.google.com/search?udm=2&q=siege+societe+generale+algerie)
- [Vidéo d'inauguration](https://www.facebook.com/societegenerale.algerie/videos/un-moment-marquant-dans-lhistoire-de-notre-banque-nous-avons-eu-le-plaisir-dinau/1564431272350762/)
- [Site officiel](https://particuliers.societegenerale.dz/fr/nous-connaitre/)

### 10.5 Charte observée sur le site
| Élément | Valeur (relevée à l'œil, à confirmer avec la charte officielle) |
|---|---|
| Rouge | proche de `#E9041E` |
| Noir | `#000000` |
| Fond | blanc, gris très clair |
| Police | Montserrat |
| Logo | carré rouge et noir barré de blanc, suivi de « Société Générale Algérie » |

### 10.6 Droits d'usage
Le logo, les photos et la vidéo appartiennent à la banque, aux architectes et aux photographes. Les utiliser
dans l'interface demande leur **autorisation** (via l'encadrante ou la banque).

## 11. Contraintes pour le designer

- Ordinateur d'abord (1366 à 1920 px de large), utilisable sur un écran plus étroit.
- Accessibilité : contrastes suffisants, navigation au clavier, l'information jamais portée par la couleur seule.
- Polices et images hébergées en local, aucun service externe au fonctionnement.
- Réalisation prévue avec Next.js, Tailwind, shadcn/ui et ECharts : rester compatible avec des composants standard.
- Ne montrer que des données fictives.

## 12. Livrables attendus

1. Une direction visuelle (couleurs, typographie, espacements, traitement de l'image du siège).
2. Les écrans prioritaires : Connexion, tableau de bord DIR, Copilot (résultat et refus), Mes accès.
3. Le gabarit commun et sa déclinaison par famille.
4. Les composants : boutons, champs, tableaux, indicateurs, messages, badges de sensibilité.
5. Les états de la section 9.
