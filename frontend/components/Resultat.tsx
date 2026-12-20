"use client";
import { useEffect, useRef, useState } from "react";
import { formater, libelleColonne, MOTIFS } from "@/lib/libelles";
import type { MesAcces, Reponse } from "@/lib/types";
import { Icone } from "./Icones";

function Graphique({ option }: { option: object }) {
  const zone = useRef<HTMLDivElement>(null);
  useEffect(() => {
    let graphe: { dispose(): void } | undefined, annule = false;
    import("echarts").then((echarts) => {
      if (annule || !zone.current) return;
      const g = echarts.init(zone.current);
      // le serveur fournit les données ; les couleurs sont celles de la charte
      g.setOption({ color: ["#245766", "#E9041E", "#8A6A46", "#3D7A8C"], ...option });
      // panneau étroit : une seule série n'a pas besoin de légende, et chaque groupe garde son nom
      const o = option as { series?: unknown[]; xAxis?: object };
      g.setOption({
        grid: { containLabel: true, left: 4, right: 8, top: 16, bottom: 4 },
        ...(o.series?.length === 1 && o.xAxis ? { legend: { show: false } } : {}),
        ...(o.xAxis ? { xAxis: { axisLabel: { interval: 0, rotate: 30, fontSize: 10 } } } : {}),
      });
      graphe = g;
    });
    return () => { annule = true; graphe?.dispose(); };
  }, [option]);
  return <div ref={zone} style={{ height: 220 }} />;
}

function Pourquoi({ reponse, fermer }: { reponse: Reponse; fermer: () => void }) {
  useEffect(() => {
    const echap = (e: KeyboardEvent) => e.key === "Escape" && fermer();
    window.addEventListener("keydown", echap);
    return () => window.removeEventListener("keydown", echap);
  }, [fermer]);
  return (
    <div role="dialog" aria-modal="true" aria-label="Pourquoi ce refus ?" className="modal-backdrop" style={{ position: "fixed", inset: 0, zIndex: 200 }} onClick={(e) => e.target === e.currentTarget && fermer()}>
      <div className="modal-card">
        <div className="modal-head"><h3>Pourquoi ce refus ?</h3></div>
        <div className="modal-body">
          <div className="refusal-card">
            <div className="refusal-head">{MOTIFS[reponse.motif ?? ""] ?? "Règle d'accès"}</div>
            <p className="refusal-body">{reponse.explication}</p>
          </div>
          {reponse.reference && (
            <div className="rule-extract">
              <div className="rule-extract-meta"><span>{reponse.reference.titre}</span></div>
              <span style={{ whiteSpace: "pre-line" }}>{reponse.reference.texte}</span>
            </div>
          )}
          <p>Cette décision vient d’une règle fixe, jamais de l’assistant. Elle est inscrite au journal d’audit sous le numéro {reponse.audit_seq}.</p>
        </div>
        <div className="modal-foot"><button type="button" className="btn btn-secondary btn-sm" onClick={fermer} autoFocus>Fermer</button></div>
      </div>
    </div>
  );
}

export default function Resultat({ reponse: r, acces }: { reponse: Reponse; acces: MesAcces }) {
  const [detail, setDetail] = useState(false);

  if (r.statut === "refus")
    return (
      <div className="msg">
        <div className="refusal-card">
          <div className="refusal-head"><Icone nom="bouclier" taille={15} /><span>Demande refusée</span></div>
          <p className="refusal-body">{r.explication}</p>
          <div className="refusal-tags"><span className="refusal-tag">{MOTIFS[r.motif ?? ""] ?? r.motif}</span></div>
          <button type="button" className="btn btn-refusal btn-xs" onClick={() => setDetail(true)}>Pourquoi ce refus ?</button>
        </div>
        {detail && <Pourquoi reponse={r} fermer={() => setDetail(false)} />}
      </div>
    );

  return (
    <div className="msg">
      <div className="msg-assistant">
        <div className="msg-assistant-head">
          <span>{r.statut === "erreur" ? "Erreur technique" : r.outil === "document" ? "Extraits de documents" : "Résultat"}</span>
          <span className="mono">Audit n° {r.audit_seq}</span>
        </div>
        <p className="msg-summary">{r.synthese ?? r.explication}</p>
        {r.equivalences?.map((e) => <p key={e.de} className="msg-footer-meta">{e.raison}</p>)}
        {r.graphique && <Graphique option={r.graphique.option_echarts} />}
        {!!r.lignes?.length && (
          <div className="table-wrap" style={{ maxHeight: 240, overflow: "auto" }}>
            <table className="data-table">
              <thead><tr>{r.colonnes!.map((c) => <th key={c}>{libelleColonne(c, acces)}</th>)}</tr></thead>
              <tbody>{r.lignes.map((l, i) => <tr key={i}>{l.map((v, j) => <td key={j} className="num">{formater(r.colonnes![j], v)}</td>)}</tr>)}</tbody>
            </table>
          </div>
        )}
        {r.extraits?.map((x) => (
          <div key={x.document + x.texte.slice(0, 20)} className="doc-excerpt">
            <div className="doc-excerpt-title">{x.titre}</div>
            <p style={{ whiteSpace: "pre-line" }}>{x.texte}</p>
            <div className="doc-excerpt-src">Source : {x.document}</div>
          </div>
        ))}
        {!!r.groupes_masques && <div className="msg-footer-meta">{r.groupes_masques} groupe(s) de moins de {acces.k} clients masqué(s)</div>}
      </div>
    </div>
  );
}
