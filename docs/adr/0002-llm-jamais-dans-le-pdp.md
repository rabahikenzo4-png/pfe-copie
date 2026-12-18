# ADR 0002 — Le LLM ne décide jamais des droits d'accès

**Statut :** accepté (Phase 0)

## Contexte
Un LLM est non déterministe et vulnérable à l'injection de prompt. Les décisions d'accès doivent être déterministes et vérifiables formellement.

## Décision
Le LLM sert uniquement à traduire l'intention et à synthétiser. La décision (*Accordé*, *Accordé avec Masquage*, *Refusé*) est rendue par le PDP (Python pur + Z3). Le package `sga.pdp` n'importe ni `sga.llm` ni aucun SDK LLM (ollama, openai, anthropic, langchain, litellm, transformers, llama_cpp), y compris indirectement.

## Vérification
Contrat `forbidden` import-linter (`backend/.importlinter`) et test AST `backend/tests/test_architecture.py`, exécutés en CI.
