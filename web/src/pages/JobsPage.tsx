// Tarefas em segundo plano (coleta de tópico novo): status, etapa e erro. Atualiza a cada 5 s.
import { useEffect } from "react";
import { api } from "../api";
import { ErrorBox } from "../components/Status";
import { useLoad } from "../components/useLoad";

export function JobsPage() {
  const { data, error, reload } = useLoad(api.jobs);
  useEffect(() => {
    const t = setInterval(reload, 5000);
    return () => clearInterval(t);
  }, [reload]);
  return (
    <section>
      <h2>Tarefas</h2>
      <ErrorBox error={error} />
      <table>
        <thead>
          <tr><th>#</th><th>Tópico</th><th>Status</th><th>Etapa</th><th>Criada</th><th>Erro</th></tr>
        </thead>
        <tbody>
          {data?.map((j) => (
            <tr key={j.job_id} className={j.status}>
              <td>{j.job_id}</td>
              <td>{String(j.params.slug ?? "—")} <span className="muted small">{j.kind === "daily_topic" ? "diária" : "novo tópico"}</span></td>
              <td>
                {j.status === "dead" ? "caixa de falhas" : j.status}
                {j.attempts > 1 && <span className="muted small"> ({j.attempts} tentativas)</span>}
                {j.status === "queued" && j.not_before && (
                  <div className="muted small">tenta às {new Date(j.not_before).toLocaleTimeString("pt-BR")}</div>
                )}
              </td>
              <td>{j.step ?? "—"}</td>
              <td>{new Date(j.created_at).toLocaleString("pt-BR")}</td>
              <td className="error small">{j.error ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}
