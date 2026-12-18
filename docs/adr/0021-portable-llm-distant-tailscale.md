# ADR 0021 — Développement sur portable, LLM distant via Tailscale, interface `LlmClient`

**Statut :** accepté (2026-12-18).
**Référence :** `docs/RAPPORT_EXPERT_REFONTE_2.md`, parties 15.1 à 15.8.
**Complète** l'ADR 0009 (LLM et Text-to-SQL).

## Contexte
- Portable de développement : Intel Core i7-1065G7 (4 cœurs, AVX-512), 12 Go de RAM, NVIDIA MX110 2 Go
  (inutilisable pour Ollama : architecture Maxwell, pilote trop ancien).
- Station du binôme : AMD Ryzen 5 7500F, 32 Go de RAM, NVIDIA RTX 5070 12 Go. Elle n'est pas toujours disponible.

## Décision
1. **Tout le projet tourne sur le portable** (PostgreSQL, Neo4j, API, frontend, tests). Seul le LLM de production
   tourne sur la station, joint par **Tailscale**.
2. **Interface `LlmClient`** (déjà présente sous forme de `Protocol`) avec trois modes choisis par `LLM_MODE` :
   - `mock` : `MockLlmClient` renvoie la requête sémantique attendue depuis des fixtures ; développement et CI ;
   - `local` : `OllamaClient` vers `http://127.0.0.1:11434`, petit modèle sur CPU ; repli ;
   - `remote` : `OllamaClient` vers la station, modèle 7B à 14B sur GPU ; benchmark et démonstration.
   `local` et `remote` sont la même classe : seule `OLLAMA_BASE_URL` change.
3. **Échec fermé** : délai de connexion de 5 s séparé du délai de génération ; station injoignable → `503 llm_indisponible`.
   `sga.settings` refuse `LLM_MODE=mock` hors `dev` et `test`.
4. **Embeddings toujours sur le CPU du portable** (`nomic-embed-text`), pour un index cohérent et un RAG utilisable
   station éteinte. `EMBED_MODE=mock` est réservé à la CI ; `embed_model` est stocké avec chaque vecteur.
5. **Sécurité de la station** : Ollama reste sur `127.0.0.1` et n'est publié que sur le tailnet (`tailscale serve`) ;
   jamais `OLLAMA_HOST=0.0.0.0` ; machine partagée (*Share*) plutôt que tailnet commun ; ACL limitée au port 11434.
6. **Mesures** : le temps réseau est mesuré à part ; versions du pilote et d'Ollama, part en GPU et mode LLM notés.

## Conséquences
- Le pipeline complet se teste sans GPU ; les mesures de qualité exigent la station.
- La démonstration a trois plans : `remote`, puis `local`, puis vidéo.
- Le plan de contrôle de Tailscale est un service cloud (données synthétiques, trafic chiffré WireGuard de bout en bout) ;
  Headscale est l'alternative auto-hébergée.
