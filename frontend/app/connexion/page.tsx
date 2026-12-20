"use client";
import "./connexion.css";
import { useEffect, useState } from "react";
import { api, ErreurApi, rafraichir } from "@/lib/api";
import { FAMILLES, POSTES } from "@/lib/libelles";
import type { Famille } from "@/lib/types";

interface Profil { sub: string; nom: string; prenom: string; famille: Famille; poste: string }

/** Retour vers une page interne seulement (jamais une adresse externe). */
function destination(): string {
  const r = new URLSearchParams(window.location.search).get("retour");
  return r && /^\/[a-z-]*$/.test(r) ? r : "/";
}

export default function Connexion() {
  const [login, setLogin] = useState("");
  const [motDePasse, setMotDePasse] = useState("");
  const [visible, setVisible] = useState(false);
  const [erreur, setErreur] = useState("");
  const [envoi, setEnvoi] = useState(false);
  const [profils, setProfils] = useState<Profil[]>([]);
  const [famille, setFamille] = useState<Famille | null>(null);
  const [service, setService] = useState<boolean | null>(null);

  useEffect(() => {
    api<{ status: string }>("/api/health").then(() => setService(true), () => setService(false));
    api<Profil[]>("/auth/demo/profils").then(setProfils, () => setProfils([])); // 404 hors dev
    rafraichir().then((ok) => ok && window.location.assign(destination()));
  }, []);

  async function connecter(url: string, corps: object) {
    setErreur(""); setEnvoi(true);
    try {
      await api(url, corps);
      window.location.assign(destination());
    } catch (e) {
      setErreur(e instanceof ErreurApi && e.statut < 500 ? e.message : "Le service est indisponible. Réessayez dans un instant.");
      setEnvoi(false);
    }
  }

  return (
    <main className="v4-screen" style={{ ["--demo-bar-h" as string]: "0px" }}>
      <section className="v4-visual" aria-label="Façade du siège de Société Générale Algérie">
        <div className="v4-visual-bg">
          <img src="/facade-siege.jpg" alt="Façade du siège de Société Générale Algérie : résille blanche, vitrages bleutés et enseigne rouge et noire." className="v4-photo" />
          <div className="v4-scrim" aria-hidden="true" />
        </div>
        <div className="v4-ribbon" aria-hidden="true">
          <svg viewBox="0 0 100 100" preserveAspectRatio="none">
            <polygon points="99.18,0 99.48,0 90.48,100 90.18,100" fill="rgba(255,255,255,0.92)" />
            <polygon points="99.48,0 100.3,0 95.854,49.4 95.034,49.4" fill="#E9041E" />
            <polygon points="95.034,49.4 95.854,49.4 95.746,50.6 94.926,50.6" fill="#FFFFFF" />
            <polygon points="94.926,50.6 95.746,50.6 91.3,100 90.48,100" fill="#000000" />
          </svg>
        </div>
        <div className="v4-visual-top"><span className="v4-location-tag">Siège · Alger</span></div>
        <div className="v4-visual-bottom">
          <div className="v4-headline">
            <div className="v4-eyebrow">Copilot Business Sécurisé</div>
            <h1>L’intelligence métier,<br />à la rigueur de la banque.</h1>
            <p>Interrogez les indicateurs de la clientèle en français. Des règles fixes vérifient vos droits et chaque demande est journalisée.</p>
          </div>
          <div className="v4-stats-bar">
            <div className="v4-stat"><strong>Seuil de 15 clients</strong><span>Aucun groupe plus petit</span></div>
            <div className="v4-stat"><strong>Journal chaîné</strong><span>Chaque action est tracée</span></div>
            <div className="v4-stat"><strong>Données synthétiques</strong><span>Aucun client réel</span></div>
          </div>
        </div>
        <div className="v4-mobile-bar" aria-hidden="true" />
      </section>

      <section className="v4-panel" aria-label="Formulaire de connexion">
        <div className="v4-panel-accent" aria-hidden="true" />
        <div className="v4-card">
          <header className="sg-official-lockup">
            <svg className="sg-emblem" width="46" height="46" viewBox="0 0 46 46" aria-hidden="true">
              <rect width="46" height="23" fill="#E9041E" /><rect y="23" width="46" height="23" fill="#000000" /><rect x="8" y="21" width="30" height="4" fill="#FFFFFF" />
            </svg>
            <div className="sg-official-text">
              <span className="sg-official-name">SOCIÉTÉ GÉNÉRALE</span>
              <span className="sg-official-sub">Algérie</span>
            </div>
          </header>
          <div className="v4-form-head">
            <h2>Connexion à l’espace siège</h2>
            <p>Réservé aux équipes Direction, Marketing, Produits, Études et Conformité. Les agences n’y ont pas accès.</p>
          </div>

          <form className="v4-form" onSubmit={(e) => { e.preventDefault(); connecter("/auth/connexion", { login, mot_de_passe: motDePasse }); }}>
            <div className="v4-field">
              <label htmlFor="login">Identifiant</label>
              <input id="login" className="v4-input" value={login} onChange={(e) => setLogin(e.target.value)} placeholder="initiale.nom" autoComplete="username" required />
            </div>
            <div className="v4-field">
              <label htmlFor="mdp">Mot de passe</label>
              <div className="v4-input-wrap">
                <input id="mdp" type={visible ? "text" : "password"} className="v4-input has-toggle" value={motDePasse} onChange={(e) => setMotDePasse(e.target.value)} autoComplete="current-password" required />
                <button type="button" className="v4-pwd-toggle" onClick={() => setVisible(!visible)} aria-pressed={visible} aria-label={visible ? "Masquer le mot de passe" : "Afficher le mot de passe"}>
                  <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" aria-hidden="true">
                    <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z" /><circle cx="12" cy="12" r="3" />{visible && <line x1="3" y1="3" x2="21" y2="21" />}
                  </svg>
                </button>
              </div>
            </div>
            {erreur && <div className="login-error-box" role="alert">{erreur}</div>}
            <button type="submit" className="v4-submit" disabled={envoi}>Se connecter <span className="v4-submit-arrow" aria-hidden="true">→</span></button>
          </form>

          {profils.length > 0 && (
            <>
              <div className="v4-divider">Mode démonstration : choisir un profil</div>
              <div className="v4-profiles-grid">
                {(Object.keys(FAMILLES) as Famille[]).map((f) => (
                  <button key={f} type="button" className={`v4-profile-tile${famille === f ? " primary" : ""}`} aria-expanded={famille === f} title={FAMILLES[f].libelle} onClick={() => setFamille(famille === f ? null : f)}>
                    <strong>{f}</strong><span>{FAMILLES[f].court}</span>
                  </button>
                ))}
              </div>
              {famille && (
                <div className="demo-profiles" style={{ marginTop: 10, maxHeight: 190, overflowY: "auto" }}>
                  {profils.filter((p) => p.famille === famille).map((p) => (
                    <button key={p.sub} type="button" className="demo-profile-btn" disabled={envoi} onClick={() => connecter("/auth/demo/session", { sub: p.sub })}>
                      <span className="demo-profile-info"><strong>{p.prenom} {p.nom}</strong><span>{POSTES[p.poste] ?? p.poste}</span></span>
                      <span className="demo-profile-arrow" aria-hidden="true">→</span>
                    </button>
                  ))}
                </div>
              )}
            </>
          )}

          <footer className="v4-footer">
            <span className="v4-status">
              {service === null ? "Vérification du service…" : service ? <><span className="v4-status-dot" />Service disponible</> : "Service injoignable"}
            </span>
            <span>Usage interne</span>
          </footer>
        </div>
      </section>
    </main>
  );
}
