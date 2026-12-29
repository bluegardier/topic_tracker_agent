// A chave de acesso (TRACKER_API_KEY do .env), guardada só neste navegador.
import { FormEvent, useState } from "react";
import { useNavigate } from "react-router-dom";
import { getKey, setKey } from "../api";

export function KeyPage() {
  const [value, setValue] = useState(getKey());
  const navigate = useNavigate();
  const submit = (e: FormEvent) => {
    e.preventDefault();
    setKey(value);
    navigate("/");
  };
  return (
    <section>
      <h2>Chave de acesso</h2>
      <p className="muted">É o valor de <code>TRACKER_API_KEY</code> no <code>.env</code>. Fica guardada só neste navegador.</p>
      <form onSubmit={submit} className="row">
        <input className="grow" type="password" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        <button type="submit" disabled={!value.trim()}>guardar</button>
      </form>
    </section>
  );
}
