// Linha do tempo de um tópico: as notícias entregues, por dia, do mais novo para o mais antigo.
import { useParams } from "react-router-dom";
import { api, Delivery } from "../api";
import { DeliveryCard } from "../components/DeliveryCard";
import { ErrorBox, Loading } from "../components/Status";
import { useLoad } from "../components/useLoad";

export function TimelinePage() {
  const { slug = "" } = useParams();
  const { data, error, loading } = useLoad(() => api.timeline(slug), [slug]);
  const days = new Map<string, Delivery[]>();
  data?.forEach((d) => days.set(d.day, [...(days.get(d.day) ?? []), d]));
  return (
    <section>
      <h2>Linha do tempo: {data?.[0]?.topic_name ?? slug}</h2>
      <Loading on={loading} />
      <ErrorBox error={error} />
      {data && data.length === 0 && <p className="muted">Nenhuma notícia entregue ainda.</p>}
      {[...days.entries()].map(([day, items]) => (
        <div key={day} className="day">
          <h3 className="date">{day}</h3>
          {items.map((d) => <DeliveryCard key={d.delivery_id} d={d} />)}
        </div>
      ))}
    </section>
  );
}
