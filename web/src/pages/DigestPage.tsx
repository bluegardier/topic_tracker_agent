// Resumo do dia: as notícias de todos os tópicos ativos e a linha "N ocultas (motivos)".
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, lastClosedDay } from "../api";
import { DeliveryCard } from "../components/DeliveryCard";
import { ErrorBox, Loading } from "../components/Status";
import { useLoad } from "../components/useLoad";

const HIDDEN: Record<string, string> = {
  fora_do_topico: "fora do tópico", misc: "misc", repeat: "repetidas", reprovado: "sem fato com prova",
  erro: "com erro", sem_dados: "sem dados",
};

export function DigestPage() {
  const [day, setDay] = useState(lastClosedDay());
  const { data, error, loading } = useLoad(() => api.digest(day), [day]);
  return (
    <section>
      <div className="row">
        <h2>Resumo do dia</h2>
        <input type="date" value={day} onChange={(e) => setDay(e.target.value)} />
      </div>
      <Loading on={loading} />
      <ErrorBox error={error} />
      {data?.map((b) => {
        const hidden = Object.entries(b.run?.hidden ?? {});
        const total = hidden.reduce((s, [, n]) => s + n, 0);
        return (
          <div key={b.topic} className="day">
            <h3><Link to={`/topicos/${b.topic}`}>{b.topic_name}</Link></h3>
            {!b.run && b.deliveries.length === 0 && <p className="muted">O dia ainda não foi rodado para este tópico.</p>}
            {b.run && (
              <p className="muted">
                {b.deliveries.length} notícia(s); {total} oculta(s)
                {total > 0 && ": " + hidden.map(([r, n]) => `${n} ${HIDDEN[r] ?? r}`).join(", ")}
              </p>
            )}
            {b.run?.warnings.map((w) => <p key={w} className="warning">aviso: {w}</p>)}
            {b.run?.errors.map((e) => <p key={e} className="error">erro: {e}</p>)}
            {b.deliveries.map((d) => <DeliveryCard key={d.delivery_id} d={d} />)}
          </div>
        );
      })}
    </section>
  );
}
