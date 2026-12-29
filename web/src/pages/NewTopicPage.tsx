// Conversa para criar um tópico: pedido livre, perguntas do agente, ficha para aprovar ("s"), cancelar ("n") ou
// corrigir. Depois de aprovar, acompanha a coleta (tarefa em segundo plano).
import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import { api, Conversation, Spec } from "../api";
import { JobProgress } from "../components/JobProgress";

type Line = { from: "user" | "agent"; text: string; spec?: Spec | null };

function SpecCard({ spec }: { spec: Spec }) {
  const list = (items: string[]) => (items.length ? items.join("; ") : "—");
  return (
    <dl className="spec">
      <dt>Nome</dt><dd>{spec.name} <code>{spec.slug}</code></dd>
      <dt>É sobre</dt><dd>{list(spec.entities)}</dd>
      <dt>Parece, mas não é</dt><dd>{list(spec.exclusions)}</dd>
      <dt>Interessa mais</dt><dd>{list(spec.interests)}</dd>
      <dt>Buscas</dt><dd>{spec.queries.map((q) => `[${q.edition}] ${q.term}`).join(" · ")}</dd>
      {spec.exclude_terms.length > 0 && (<><dt>Fora da busca</dt><dd>{list(spec.exclude_terms)}</dd></>)}
    </dl>
  );
}

export function NewTopicPage() {
  const [lines, setLines] = useState<Line[]>([]);
  const [conv, setConv] = useState<Conversation | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const finished = conv && ["saved", "cancelled", "gave_up"].includes(conv.status);

  const send = async (message: string) => {
    if (!message.trim()) return;
    setBusy(true);
    setError(null);
    setLines((l) => [...l, { from: "user", text: message }]);
    try {
      const next = conv ? await api.reply(conv.conversation_id, message) : await api.startConversation(message);
      setConv(next);
      setLines((l) => [...l, { from: "agent", text: next.status === "confirm" ? "Ficha proposta:" : next.text, spec: next.spec }]);
      setText("");
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send(text);
  };

  return (
    <section>
      <h2>Novo tópico</h2>
      <p className="muted">
        Diga o que você quer acompanhar. O agente pergunta o que faltar e mostra a ficha; nada é gravado sem o seu
        “aprovar”.
      </p>
      <div className="chat">
        {lines.map((l, i) => (
          <div key={i} className={`bubble ${l.from}`}>
            {l.text}
            {l.spec && <SpecCard spec={l.spec} />}
          </div>
        ))}
        {busy && <div className="bubble agent muted">pensando…</div>}
      </div>
      {error && <p className="error">{error}</p>}
      {conv && !finished && <p className="muted small">voltas: {conv.turns} de {conv.max_turns}</p>}
      {!finished && (
        <form onSubmit={submit} className="row">
          <input
            className="grow"
            value={text}
            onChange={(e) => setText(e.target.value)}
            placeholder={!conv ? "ex.: quero acompanhar o Hollow Knight Silksong" : conv.status === "confirm" ? "ou escreva uma correção" : "sua resposta"}
            disabled={busy}
            autoFocus
          />
          <button type="submit" disabled={busy || !text.trim()}>enviar</button>
          {conv?.status === "confirm" && (
            <>
              <button type="button" className="primary" disabled={busy} onClick={() => send("s")}>aprovar</button>
              <button type="button" disabled={busy} onClick={() => send("n")}>cancelar</button>
            </>
          )}
        </form>
      )}
      {conv?.status === "saved" && conv.job_id && (
        <>
          <JobProgress id={conv.job_id} />
          <p><Link to={`/topicos/${conv.topic}`}>Abrir a linha do tempo de {conv.topic}</Link></p>
        </>
      )}
      {finished && (
        <button onClick={() => { setConv(null); setLines([]); }}>começar outra conversa</button>
      )}
    </section>
  );
}
