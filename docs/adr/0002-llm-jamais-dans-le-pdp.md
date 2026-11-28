# ADR-0002 — Le LLM ne décide jamais des droits d'accès

**Statut :** accepté (Phase 0)

**Décision :** toute décision d'accès (RBAC, ABAC, MLS, SoD, UCON, k-anonymat) est rendue par le PDP symbolique déterministe (Python + Z3). Le LLM ne fait qu'extraire l'intention et générer/synthétiser.

**Application :** contrats `import-linter` interdisant à `sga.pdp` et `sga.optimizer` d'importer `sga.llm` ou toute bibliothèque LLM (y compris indirectement). `tests/test_architecture.py` prouve que le contrat détecte une violation injectée.

**Conséquence :** le flux est LLM → candidats ; PDP → décision ; PEP → application. Jamais l'inverse.
