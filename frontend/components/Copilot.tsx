"use client";
import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { api, ErreurApi } from "@/lib/api";
import type { MesAcces, Reponse } from "@/lib/types";
import { Icone } from "./Icones";
import Resultat from "./Resultat";

type Message = { question: string; reponse?: Reponse; panne?: string };

const EXEMPLES: Record<string, string[]> = {
  DIR: ["Combien de clients par segment ?", "Que veut dire taux de détention ?"],
  MKT: ["Combien de clients par wilaya ?", "Que veut dire score d'appétence ?"],
  PRD: ["Taux de détention de mon produit par segment", "Que veut dire score d'appétence ?"],
  DAT: ["Combien de clients par tranche d'âge ?", "Que veut dire clients sans mouvement ?"],
  AUD: ["Que prévoit la politique de révocation des accès ?"],
};

export default function Copilot({ acces, page, indisponible }: { acces: MesAcces; page: string; indisponible: boolean }) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [texte, setTexte] = useState("");
  const [attente, setAttente] = useState(false);
  const fin = useRef<HTMLDivElement>(null);
  const requetes = useQueryClient();
  useEffect(() => { fin.current?.scrollIntoView({ block: "nearest" }); }, [messages, attente]);

  async function demander(question: string) {
    const q = question.trim();
    if (!q || attente) return;
    setTexte(""); setAttente(true);
    setMessages((m) => [...m, { question: q }]);
    let suite: Partial<Message>;
    try {
      suite = { reponse: await api<Reponse>("/api/ask", { question: q }) };
    } catch (e) {
      suite = { panne: e instanceof ErreurApi ? e.message : "Le service est injoignable." };
    }
    setMessages((m) => [...m.slice(0, -1), { question: q, ...suite }]);
    setAttente(false);
    requetes.invalidateQueries({ queryKey: ["questions"] });
  }

  return (
    <aside className="copilot-panel" aria-label="Assistant Copilot en français">
      <div className="copilot-header">
        <div className="copilot-title-row">
          <span className="copilot-icon"><Icone nom="etoile" taille={15} /></span>
          <div><strong>Copilot SGA</strong><span>Droits vérifiés par des règles fixes</span></div>
        </div>
        <button type="button" className="btn btn-ghost btn-xs" onClick={() => setMessages([])} disabled={attente}>Effacer</button>
      </div>
      <div className="copilot-context-bar">
        <span className="context-chip">Page : {page}</span>
        <span className="num">10 questions par minute</span>
      </div>
      {indisponible && (
        <div className="notice-box" role="status"><strong>Le moteur de langage est indisponible.</strong> Le reste de l’application fonctionne.</div>
      )}
      <div className="copilot-quick">
        <div className="copilot-quick-label">Exemples</div>
        <div className="quick-chips">
          {EXEMPLES[acces.famille].map((q) => <button key={q} type="button" className="quick-chip" onClick={() => demander(q)}>{q}</button>)}
        </div>
      </div>
      <div className="copilot-messages" aria-live="polite">
        {messages.map((m, i) => (
          <div key={i} style={{ display: "contents" }}>
            <div className="msg msg-user">{m.question}</div>
            {m.reponse && <Resultat reponse={m.reponse} acces={acces} />}
            {m.panne && <div className="msg"><div className="msg-assistant"><p className="msg-summary">{m.panne}</p></div></div>}
          </div>
        ))}
        {attente && <div className="copilot-loading"><span className="spinner" />Analyse en cours…</div>}
        <div ref={fin} />
      </div>
      <div className="copilot-composer">
        <form onSubmit={(e) => { e.preventDefault(); demander(texte); }}>
          <div className="composer-box">
            <textarea className="composer-input" rows={2} maxLength={500} value={texte} onChange={(e) => setTexte(e.target.value)}
              onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); demander(texte); } }}
              placeholder="Posez une question en français…" aria-label="Question pour le Copilot" />
            <button type="submit" className="btn btn-primary btn-sm" disabled={attente || !texte.trim()} style={{ height: 40 }}>Envoyer</button>
          </div>
          <div className="composer-meta"><span>Chaque question est journalisée</span><span>Entrée pour envoyer</span></div>
        </form>
      </div>
    </aside>
  );
}
