// Acompanha uma tarefa em segundo plano (consulta a cada 3 s até terminar).
import { useEffect, useState } from "react";
import { api, Job } from "../api";

export function JobProgress({ id, onDone }: { id: number; onDone?: (job: Job) => void }) {
  const [job, setJob] = useState<Job | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let stop = false;
    const tick = async () => {
      try {
        const j = await api.job(id);
        if (stop) return;
        setJob(j);
        if (j.status === "done" || j.status === "failed" || j.status === "dead") return onDone?.(j);
      } catch (e) {
        setError((e as Error).message);
      }
      if (!stop) setTimeout(tick, 3000);
    };
    tick();
    return () => {
      stop = true;
    };
  }, [id]); // eslint-disable-line react-hooks/exhaustive-deps
  if (error) return <p className="error">{error}</p>;
  if (!job) return <p className="muted">tarefa {id}…</p>;
  const steps = Object.keys(job.progress);
  return (
    <div className={`job ${job.status}`}>
      <strong>Tarefa {job.job_id}</strong>: {job.status}
      {job.step && job.status === "running" && <> — última etapa concluída: {job.step}</>}
      {job.status === "queued" && job.not_before && (
        <> — nova tentativa às {new Date(job.not_before).toLocaleTimeString("pt-BR")}</>
      )}
      {job.status === "dead" && <> — desistiu depois de {job.attempts} tentativas</>}
      {steps.length > 0 && <p className="muted">feito: {steps.join(", ")}</p>}
      {job.error && <p className="error">{job.error}</p>}
    </div>
  );
}
