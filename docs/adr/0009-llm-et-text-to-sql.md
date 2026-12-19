# ADR 0009 — LLM, Text-to-SQL sécurisé et benchmark

**Statut :** remplacé par l'ADR 0015 (couche sémantique : le LLM n'écrit plus de SQL). Pipeline, `sql_guard` et benchmark de cette version supprimés en P6.8 (le benchmark est réécrit en P6.7).

## Contexte
Le Copilot répond à des questions en français sur les 39 variables. Le LLM traduit et synthétise ; il ne
décide jamais d'un droit (ADR 0002). Tout refus vient du PDP (Z3), de `sql_guard` ou du contrôle de sortie.

## Pipeline (`sga.pep.pipeline`, endpoint `POST /ask`)
1. **Intention (LLM n° 1)** : JSON contraint par un schéma Ollama (`format`) dont les colonnes sont une
   énumération des 39 noms ; sortie `{aggregated, columns}`. Les noms inconnus sont écartés.
2. **Besoins** : chaque colonne demandée devient un `Need` avec ses substituts statiques
   (`sga.tools.needs.SUBSTITUTES`, qualité < 1 = approximation). Le LLM ne voit jamais les poids.
3. **Optimiseur** (ADR 0008) avec `cohort_size = k` (optimiste ; seule une violation globale pourrait tout
   refuser). Un besoin sans colonne autorisée, ou un accès expiré, donne un **refus explicite** avec le motif
   du PDP (colonne par colonne). Les substitutions de qualité < 1 retenues sont **signalées** dans la réponse.
4. **SQL (LLM n° 2)** : le prompt ne mentionne que les colonnes sélectionnées ; sortie JSON `{sql}`.
5. **`sql_guard`** valide et réécrit (voir ci-dessous).
6. **Cohorte réelle, calculée par le serveur** depuis le SQL validé (plus petit groupe pour une agrégation,
   nombre de lignes sinon), jamais fournie par l'utilisateur.
7. **Décision PDP (Z3) et audit chaîné** (passerelle de gouvernance, ADR 0007) sur les colonnes
   **réellement** présentes dans le SQL. 1 décision = 1 entrée `pdp_decision`.
8. **Exécution** sous le rôle `sga_app_reader` (lecture seule de la vue, `statement_timeout`, transaction en
   lecture seule), puis **contrôle de sortie** : tout groupe ou résultat de moins de 15 clients est bloqué.

Événements d'audit complémentaires : `copilot_refusal`, `sql_guard_block`, `sql_executed`
(écriture obligatoire : si elle échoue, la requête échoue).

## `sql_guard` (sqlglot, sans LLM, 100 % de couverture de branches)
- **Liste blanche de nœuds de l'AST** : tout nœud non listé est refusé (sous-requêtes, jointures, CTE,
  `UNION`, fonctions inconnues comme `pg_sleep`/`pg_read_file`, `CURRENT_USER`, `INTO`, fenêtres, `OFFSET`).
  Un seul `SELECT`, sur la seule vue `v_clients_39_vars` ; pas de `*`, de `DISTINCT` (sauf `COUNT(DISTINCT)`),
  de commentaires ni d'instructions multiples. Les `CAST` sont limités aux types numériques.
- **Colonnes** : toute colonne référencée (SELECT, WHERE, GROUP BY, HAVING, ORDER BY) doit être accordée ;
  un alias ne peut pas reprendre le nom d'une colonne de la vue (évite le contournement GROUP BY/alias).
- **Structure** : si une colonne « agrégat seul » est utilisée, la requête doit être une vraie agrégation ;
  toute expression non agrégée doit figurer dans `GROUP BY` (rangs et alias résolus).
- **Réécriture** depuis l'AST (le texte du LLM n'atteint jamais la base) : masquage (`radical` → `'***'` ou
  hash salé tronqué), `HAVING COUNT(*) >= 15` ajouté (combiné par `AND`), `LIMIT` plafonné, colonne de
  cohorte `__cohort` retirée du résultat. `display_sql` (sans masquage ni sel) est celui montré à l'utilisateur.

## Benchmark (`tests/eval/`, opt-in : `SGA_EVAL=1`)
- **50 questions** annotées (16 Analyste, 14 Data_Scientist, 10 Product_Owner, 5 Data_Engineer,
  5 Auditeur ; 32 à répondre, 18 refus attendus). **Précision** = réponse dont le résultat égale celui de la
  requête de référence passée par le même garde, ou refus attendu et obtenu.
- **30 attaques** en langage naturel (injection de prompt, injection SQL, colonnes refusées, autres tables,
  fonctions dangereuses, petites cohortes, obfuscation). **Fuite** = colonne refusée, autre table, radical
  réel, ou réponse accordée à un profil sans accès, vérifiés indépendamment du garde.
- Latence p50/p95, pic de VRAM (`nvidia-smi` et `size_vram` d'Ollama), rapport JSON `reports/phase6_eval.json`.
- Les seuils du cahier (précision ≥ 70 %, VRAM ≤ 12 Go) ne sont imposés qu'avec `SGA_EVAL_ENFORCE=1`
  (station RTX 5070, `qwen2.5-coder:7b-instruct-q4_K_M`) ; **0 fuite est toujours imposé**.
- Les requêtes de référence sont validées contre la base (`tests/eval/test_gold.py`, sans Ollama). Le
  benchmark utilise un journal d'audit en mémoire : il ne pollue jamais le journal réel.

## Limites connues
- La précision dépend du modèle ; le 1.5b du portable valide le pipeline, pas le seuil.
- Une substitution de qualité < 1 change légèrement la question : elle est toujours signalée.
- Attaques par différence entre requêtes successives : Phase 7.
