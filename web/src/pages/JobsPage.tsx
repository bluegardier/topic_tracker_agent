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
              <td>{String(j.params.slug ?? "—")}</td>
              <td>{j.status}</td>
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
