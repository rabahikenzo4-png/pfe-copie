export class ErreurApi extends Error {
  constructor(public statut: number, public code: string, message: string) { super(message); }
}

async function envoyer(url: string, corps?: unknown): Promise<Response> {
  return fetch(url, {
    method: corps === undefined ? "GET" : "POST",
    headers: corps === undefined ? undefined : { "content-type": "application/json" },
    body: corps === undefined ? undefined : JSON.stringify(corps),
    credentials: "same-origin",
    cache: "no-store",
  });
}

let rafraichissement: Promise<boolean> | null = null;
/** Un seul rafraîchissement à la fois : le jeton de session tourne à chaque usage. */
export function rafraichir(): Promise<boolean> {
  rafraichissement ??= fetch("/auth/rafraichir", { method: "POST" })
    .then((r) => r.ok, () => false)
    .finally(() => { rafraichissement = null; });
  return rafraichissement;
}

export async function api<T>(url: string, corps?: unknown): Promise<T> {
  let r = await envoyer(url, corps);
  if (r.status === 401 && !url.startsWith("/auth/")) {
    if (await rafraichir()) r = await envoyer(url, corps);
    if (r.status === 401) window.location.assign("/connexion");
  }
  if (!r.ok) {
    const e = await r.json().catch(() => ({}));
    throw new ErreurApi(r.status, e.erreur ?? "erreur", e.detail ?? "Le service est indisponible.");
  }
  return (r.status === 204 ? undefined : await r.json()) as T;
}
