# Frontend (P9)

Next.js 14, TypeScript, TanStack Query, ECharts. Le style vient des maquettes retenues le 2026-12-20
(`app/globals.css`, `app/connexion/connexion.css`) : ni Tailwind ni shadcn/ui. Gestionnaire : **npm**.

```powershell
docker start sga-v2-postgres-1 sga-v2-neo4j-1
uv run --no-sync --directory backend python scripts/dev_api.py          # ajouter --mock : réponses enregistrées
npm --prefix frontend install
npm --prefix frontend run dev                                           # http://localhost:3000
```

Utiliser `http://localhost:3000` (Next réécrit `127.0.0.1` en `localhost`, et les cookies diffèrent).
`API_URL` désigne l'API (défaut `http://127.0.0.1:8000`).

**Image du siège** (`public/facade-siege.jpg`) et logo : usage à autoriser par la banque ou les
photographes avant toute publication (`docs/DESIGN.md`, 10.6).
