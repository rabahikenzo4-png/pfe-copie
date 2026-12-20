# Plan P9 : frontend (direction visuelle inspirée du siège SGA)

Proposition du 2026-12-19. **À valider avant de coder.**
Complète le bloc « REPRISE : P9 » de `CHECKPOINT.md` : routes, découpage et décisions validées ne changent pas.
Maquette : `archive/maquettes/p9_maquette.html`.

## 1. Références

| Source | Ce qu'on en retient |
|---|---|
| [enia architectes, siège SGA (Alger)](https://www.enia.fr/fr/projet/societe-generale-algerie) | Double peau en béton fibré blanc faisant brise-soleil, plus ou moins dense selon les niveaux et les orientations ; volume sculpté |
| Vidéo d'inauguration (page Facebook de la banque) | Façade blanche, vitrages bleutés, entrée horizontale sombre ; hall blanc et bois clair |
| [Site SGA](https://particuliers.societegenerale.dz/fr/nous-connaitre/) | Barre noire, onglet actif rouge, fond blanc, cartes à bordure fine, police Montserrat |

Les photos et la vidéo appartiennent à leurs auteurs : elles ne sont **pas** copiées dans l'application.
Le motif de façade est redessiné en CSS.

## 2. De l'architecture à l'interface

| Bâtiment | Interface |
|---|---|
| Silhouette du siège : deux volumes, fente sombre, brise-soleil, socle en porte-à-faux, au crépuscule | Dessin fidèle sur l'écran de connexion uniquement |
| Lignes fines et régulières de la façade | Filets à la place des cadres ; beaucoup de blanc |
| Vitrages bleutés | Couleur des graphiques |

**Style : épuré.** Pas de cartes encadrées, de badges ni de motifs décoratifs sur les écrans de travail.
Titres en graisse légère, un seul filet rouge pour la marque et l'onglet actif, bouton principal noir.

## 3. Jetons de design

| Jeton | Valeur | Usage |
|---|---|---|
| `--noir` | `#000000` | barre supérieure, titres |
| `--rouge` | `#E9041E` | marque et onglet actif (filets seulement) |
| `--fond` | `#FAFAF9` | panneau Copilot |
| `--surface` | `#FFFFFF` | fond de page |
| `--trait` | `#E8E8E6` | filets |
| `--gris` | `#73757A` | texte secondaire |
| `--vitrage` | `#315A76` | graphiques |

- Police : Montserrat (`next/font`, servie localement), chiffres tabulaires dans les tableaux.
- Thème ECharts unique côté front : le serveur n'impose aucune couleur dans `option_echarts`.
- Le rouge est réservé à la marque. Il ne code **ni** une famille **ni** une valeur de graphique.
- **Un refus n'est pas une panne** : bloc neutre, filet noir, motif et « Pourquoi ? ». Les erreurs techniques
  ont leur propre style (ambre).

**Changement par rapport au plan validé** : « une couleur par famille » devient « une charte SGA commune, la famille
est affichée par son nom et un accent discret ». Cinq couleurs vives diluent l'identité.

## 4. Gabarit commun

- Barre blanche fine : nom, pages de la famille puis « Mes accès » et « Mes questions », famille, état du LLM,
  profil, déconnexion. Pas de menu latéral.
- Zone centrale : titre, indicateurs (4 au plus), graphiques, tableau.
- Panneau Copilot à droite (380 px, repliable) ; en tiroir sous 1100 px.

## 5. Découpage (inchangé, avec l'apport visuel)

| Étape | Contenu visuel ajouté |
|---|---|
| P9.0 backend | aucun |
| P9.1 socle | jetons, thème ECharts, gabarit, connexion avec le dessin du siège, bloc de refus |
| P9.2 DIR | tableau de bord de référence, export PDF à la charte |
| P9.3 à P9.5 | réutilisation du gabarit |
| P9.6 qualité | contraste AA, clavier, `prefers-reduced-motion`, captures Playwright |

## 6. À confirmer

- **Logo officiel** : la maquette n'en utilise pas. L'ajouter seulement avec l'accord de la banque ou de l'encadrante.
- **Photo du siège** sur la connexion : seulement si la banque en fournit une avec autorisation.
