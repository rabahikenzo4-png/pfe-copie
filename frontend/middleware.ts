import { createRemoteJWKSet, jwtVerify } from "jose";
import { NextRequest, NextResponse } from "next/server";

const API = process.env.API_URL ?? "http://127.0.0.1:8000";
const cles = createRemoteJWKSet(new URL(`${API}/.well-known/jwks.json`));

/** Filtre d'affichage seulement : l'API revérifie chaque requête (signature, révocation). */
export async function middleware(req: NextRequest) {
  const jeton = req.cookies.get("sga_acces")?.value;
  if (jeton) {
    try {
      await jwtVerify(jeton, cles, { issuer: "sga-api", audience: "sga", algorithms: ["RS256"] });
      return NextResponse.next();
    } catch {
      // jeton expiré ou invalide : la page de connexion tente le rafraîchissement
    }
  }
  // Next réécrit 127.0.0.1 en localhost : l'adresse à utiliser est http://localhost:3000
  const cible = new URL("/connexion", req.url);
  if (req.nextUrl.pathname !== "/") cible.searchParams.set("retour", req.nextUrl.pathname);
  return NextResponse.redirect(cible);
}

export const config = { matcher: ["/", "/mes-acces", "/mes-questions", "/tableau-de-bord", "/carte", "/produit", "/etudes", "/segments", "/retention", "/campagnes", "/audit/:chemin*"] };
