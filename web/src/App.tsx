import { Navigate, NavLink, Route, Routes } from "react-router-dom";
import { getKey } from "./api";
import { DigestPage } from "./pages/DigestPage";
import { JobsPage } from "./pages/JobsPage";
import { KeyPage } from "./pages/KeyPage";
import { NewTopicPage } from "./pages/NewTopicPage";
import { TimelinePage } from "./pages/TimelinePage";
import { TopicsPage } from "./pages/TopicsPage";

export function App() {
  const hasKey = Boolean(getKey());
  return (
    <>
      <nav>
        <strong>Topic Tracker</strong>
        <NavLink to="/" end>Resumo do dia</NavLink>
        <NavLink to="/topicos">Tópicos</NavLink>
        <NavLink to="/novo">Novo tópico</NavLink>
        <NavLink to="/tarefas">Tarefas</NavLink>
        <NavLink to="/chave">Chave</NavLink>
      </nav>
      <main>
        <Routes>
          <Route path="/chave" element={<KeyPage />} />
          {!hasKey && <Route path="*" element={<Navigate to="/chave" replace />} />}
          <Route path="/" element={<DigestPage />} />
          <Route path="/topicos" element={<TopicsPage />} />
          <Route path="/topicos/:slug" element={<TimelinePage />} />
          <Route path="/novo" element={<NewTopicPage />} />
          <Route path="/tarefas" element={<JobsPage />} />
          <Route path="*" element={<p>Página não encontrada.</p>} />
        </Routes>
      </main>
    </>
  );
}
