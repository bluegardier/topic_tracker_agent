// Lista de tópicos: ativo/parado, última entrega, apagar (pede o slug digitado) e criar um novo.
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, Topic } from "../api";
import { ErrorBox, Loading } from "../components/Status";
import { useLoad } from "../components/useLoad";

export function TopicsPage() {
  const { data, error, loading, reload } = useLoad(api.topics);
  const [deleting, setDeleting] = useState<Topic | null>(null);
  const [typed, setTyped] = useState("");
  const [actionError, setActionError] = useState<Error | null>(null);

  const toggle = async (t: Topic) => {
    try {
      await api.setActive(t.slug, !t.active);
      reload();
    } catch (e) {
      setActionError(e as Error);
    }
  };
  const remove = async () => {
    if (!deleting) return;
    try {
      await api.deleteTopic(deleting.slug);
      setDeleting(null);
      setTyped("");
      reload();
    } catch (e) {
      setActionError(e as Error);
    }
  };

  return (
    <section>
      <div className="row">
        <h2>Tópicos</h2>
        <Link className="button" to="/novo">+ novo tópico</Link>
      </div>
      <Loading on={loading} />
      <ErrorBox error={error ?? actionError} />
      <table>
        <thead>
          <tr>
            <th>Tópico</th>
            <th>Situação</th>
            <th>Entregas</th>
            <th>Última</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {data?.map((t) => (
            <tr key={t.slug} className={t.active ? "" : "inactive"}>
              <td>
                <Link to={`/topicos/${t.slug}`}>{t.name}</Link>
                <div className="muted small">{t.entities.join(", ")}</div>
              </td>
              <td>{t.active ? "rastreando" : "parado"}</td>
              <td>{t.deliveries}</td>
              <td>{t.last_delivery_day ?? "—"}</td>
              <td className="actions">
                <button onClick={() => toggle(t)}>{t.active ? "parar" : "voltar a rastrear"}</button>
                <button className="danger" onClick={() => setDeleting(t)}>apagar</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {deleting && (
        <div className="dialog">
          <p>
            Apagar <strong>{deleting.name}</strong> remove de vez o tópico, as notícias, os artigos que só ele trouxe e o
            feedback. <strong>Não tem volta.</strong> Para parar sem apagar, use “parar”.
          </p>
          <p>Digite <code>{deleting.slug}</code> para confirmar:</p>
          <input value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus />
          <div className="actions">
            <button className="danger" disabled={typed !== deleting.slug} onClick={remove}>apagar de vez</button>
            <button onClick={() => { setDeleting(null); setTyped(""); }}>desistir</button>
          </div>
        </div>
      )}
    </section>
  );
}
