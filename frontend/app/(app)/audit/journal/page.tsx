"use client";
import { Fragment, useState } from "react";
import { Bloc, Reserve } from "@/components/Blocs";
import { dateHeure, etatDe, useAudit, useFamille } from "@/lib/audit";

interface Entree { seq: number; date: string; sub: string; famille: string; type: string; verdict: string; detail: object }
interface Journal { total: number; page: number; taille: number; types: string[]; entrees: Entree[] }
interface Verification { ok: boolean; entrees: number; tete: string; erreur: string | null; seq_rompue: number | null }

export default function Page() {
  return <Reserve attendue="AUD" famille={useFamille()}><Contenu /></Reserve>;
}

function Chaine() {
  const q = useAudit<Verification>("/api/aud/journal/verification");
  const v = q.data;
  return (
    <Bloc titre="Intégrité du journal" sousTitre="Chaque entrée porte l’empreinte de la précédente" etat={etatDe(q)}>
      {v && (
        <p role="status">
          {v.ok ? <><strong>Chaîne intacte</strong> : {v.entrees} entrées vérifiées. Empreinte de tête <span className="mono">{v.tete.slice(0, 16)}…</span></>
            : <strong>Chaîne rompue à l’entrée {v.seq_rompue} ({v.erreur}).</strong>}
        </p>
      )}
      <button type="button" className="btn btn-secondary btn-sm" disabled={q.isFetching} onClick={() => q.refetch()}>Vérifier la chaîne</button>
    </Bloc>
  );
}

function Contenu() {
  const [filtres, setFiltres] = useState({ sub: "", type: "", verdict: "", du: "", au: "" });
  const [page, setPage] = useState(1);
  const [ouverte, setOuverte] = useState(0);
  const params = new URLSearchParams(Object.entries(filtres).filter(([, v]) => v));
  params.set("page", String(page));
  const q = useAudit<Journal>(`/api/aud/journal?${params}`);
  const j = q.data;

  function appliquer(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const lire = (nom: string) => String(f.get(nom) ?? "").trim();
    setFiltres({ sub: lire("sub"), type: lire("type"), verdict: lire("verdict"), du: lire("du"), au: lire("au") });
    setPage(1);
  }

  return (
    <>
      <Chaine />
      <Bloc titre="Journal d’audit" sousTitre={j ? `${j.total} entrées, les plus récentes d’abord` : undefined} etat={etatDe(q)}>
        <form className="filtres" onSubmit={appliquer}>
          <label>Utilisateur (identifiant)<input className="input" name="sub" placeholder="u-dir-01" /></label>
          <label>Type<select className="input" name="type"><option value="">Tous</option>{j?.types.map((t) => <option key={t}>{t}</option>)}</select></label>
          <label>Verdict<select className="input" name="verdict"><option value="">Tous</option>{["ok", "refus", "erreur", "echec", "alerte"].map((v) => <option key={v}>{v}</option>)}</select></label>
          <label>Du<input className="input" type="date" name="du" /></label>
          <label>Au<input className="input" type="date" name="au" /></label>
          <button type="submit" className="btn btn-primary btn-sm">Filtrer</button>
        </form>
        {j?.entrees.length === 0 && <p>Aucune entrée pour ces filtres.</p>}
        <div className="table-wrap">
          <table className="data-table">
            <thead><tr><th>N°</th><th>Date</th><th>Utilisateur</th><th>Type</th><th>Verdict</th></tr></thead>
            <tbody>
              {j?.entrees.map((e) => (
                <Fragment key={e.seq}>
                  <tr>
                    <td className="num"><button type="button" className="lien-ligne" aria-expanded={ouverte === e.seq} onClick={() => setOuverte(ouverte === e.seq ? 0 : e.seq)}>{e.seq}</button></td>
                    <td>{dateHeure(e.date)}</td><td>{e.sub} ({e.famille})</td><td>{e.type}</td><td>{e.verdict}</td>
                  </tr>
                  {ouverte === e.seq && <tr><td colSpan={5}><pre className="detail-audit">{JSON.stringify(e.detail, null, 2)}</pre></td></tr>}
                </Fragment>
              ))}
            </tbody>
          </table>
        </div>
        {j && (
          <div className="page-outils">
            <button type="button" className="btn btn-secondary btn-sm" disabled={page === 1} onClick={() => setPage(page - 1)}>Plus récentes</button>
            <span>Page {page} sur {Math.max(1, Math.ceil(j.total / j.taille))}</span>
            <button type="button" className="btn btn-secondary btn-sm" disabled={page * j.taille >= j.total} onClick={() => setPage(page + 1)}>Plus anciennes</button>
          </div>
        )}
      </Bloc>
    </>
  );
}
