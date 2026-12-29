// Uma notícia entregue: selos, resumo, fatos com status, fontes com link e os botões de feedback.
import { useState } from "react";
import { api, CATEGORIES, Category, Delivery, FeedbackKind } from "../api";

const FEEDBACK: { kind: FeedbackKind; label: string }[] = [
  { kind: "util", label: "útil" },
  { kind: "repetida", label: "repetida" },
  { kind: "irrelevante", label: "irrelevante" },
  { kind: "categoria_errada", label: "categoria errada" },
];

export function DeliveryCard({ d, showTopic = false }: { d: Delivery; showTopic?: boolean }) {
  const [given, setGiven] = useState<string[]>(d.feedback.map((f) => f.kind));
  const [picking, setPicking] = useState(false);
  const [category, setCategory] = useState<Category>("rumor");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);

  const send = async (kind: FeedbackKind) => {
    if (kind === "categoria_errada" && !picking) return setPicking(true);
    try {
      await api.feedback(d.delivery_id, kind, kind === "categoria_errada" ? category : undefined, note);
      setGiven([...given, kind]);
      setPicking(false);
      setNote("");
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const tag = !d.verified ? "sem verificação" : d.novelty === "new" ? "nova" : "atualização";
  return (
    <article className="card">
      <header>
        {showTopic && <span className="badge topic">{d.topic_name}</span>}
        <span className={`badge ${d.verified ? d.novelty : "unverified"}`}>{tag}</span>
        <span className="badge">{d.category}</span>
        <span className={`badge imp-${d.importance}`}>importância {d.importance}</span>
        <span className="badge muted">confiança {d.confidence.toFixed(2)}</span>
      </header>
      <h3>{d.headline}</h3>
      <p>{d.summary}</p>
      {d.facts.length > 0 && (
        <ul className="facts">
          {d.facts.map((f, i) => (
            <li key={i}>
              {f.text} {f.status === "rumor" && <span className="badge rumor">rumor</span>}
              <blockquote>“{f.quote}”</blockquote>
            </li>
          ))}
        </ul>
      )}
      {d.sources.length > 0 && (
        <p className="sources">
          Fontes:{" "}
          {d.sources.map((s, i) => (
            <span key={s.article_id}>
              {i > 0 && " · "}
              <a href={s.url} target="_blank" rel="noreferrer noopener" title={s.title}>
                {s.source ?? "fonte"}
              </a>
            </span>
          ))}
        </p>
      )}
      <footer className="feedback">
        {FEEDBACK.map((f) => (
          <button key={f.kind} className={given.includes(f.kind) ? "given" : ""} onClick={() => send(f.kind)}>
            {given.includes(f.kind) ? "✓ " : ""}
            {f.label}
          </button>
        ))}
        <input placeholder="nota (opcional)" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
        {picking && (
          <span>
            categoria certa:{" "}
            <select value={category} onChange={(e) => setCategory(e.target.value as Category)}>
              {CATEGORIES.filter((c) => c !== d.category).map((c) => (
                <option key={c}>{c}</option>
              ))}
            </select>{" "}
            <button onClick={() => send("categoria_errada")}>enviar</button>
          </span>
        )}
        {error && <span className="error">{error}</span>}
      </footer>
    </article>
  );
}
