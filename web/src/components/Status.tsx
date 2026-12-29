import { Link } from "react-router-dom";
import { ApiError } from "../api";

export function ErrorBox({ error }: { error: Error | null }) {
  if (!error) return null;
  if (error instanceof ApiError && error.status === 401)
    return (
      <p className="error">
        Chave de acesso ausente ou errada. <Link to="/chave">Informar a chave</Link>
      </p>
    );
  return <p className="error">{error.message}</p>;
}

export function Loading({ on }: { on: boolean }) {
  return on ? <p className="muted">carregando…</p> : null;
}
