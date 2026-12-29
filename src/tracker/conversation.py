"""Grafo de conversa do T2 (passo 1): do pedido livre à ficha do tópico (TopicSpec) gravada no banco.

    START -> draft -> check --(falta algo)--> ask ------------> draft
                       |                                        ^
                       +--(completa)--> propose --(correção)----+
                                          |--(s)--> save -> END
                                          +--(n)--> END
    qualquer ponto com turns == MAX_TURNS -> give_up -> END

`ask` e `propose` param o grafo com `interrupt()` e esperam o usuário (precisa de checkpointer + thread_id).
A aprovação é uma resposta fixa ("s"), lida em código: o LLM nunca decide que o usuário aprovou.
Escrito pelo Claude a pedido do usuário (2026-12-28). Desenho: docs/agente/conversa_topico.md.

Uso: `uv run python -m tracker.conversation` (pergunta no terminal).
"""

import uuid
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, SystemMessage
from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.message import add_messages
from langgraph.types import Command, interrupt
from langchain_core.exceptions import OutputParserException
from pydantic import ValidationError

from tracker.node_errors import retry_policy
from tracker.prompts import SYSTEM_PROMPT, TOPIC_SPEC_PROMPT
from tracker.schemas import TopicSpec
from tracker.topic_spec import IncompleteSpec, gaps, validation_problems

MAX_TURNS = 6  # quantas vezes o grafo pode parar para esperar o usuário
YES, NO = {"s", "sim", "y", "yes"}, {"n", "nao", "não", "no", "cancelar"}


class ConversationState(TypedDict):
    messages: Annotated[list[AnyMessage], add_messages]
    request: str
    draft: TopicSpec | None
    problems: list[str]          # o que perguntar/corrigir agora
    asked: list[str]             # campos das perguntas não bloqueantes já feitas (não repetir)
    turns: int                   # quantas vezes o grafo parou para o usuário
    decision: str | None         # resposta à proposta: approve | cancel | correct
    status: str | None           # saved | cancelled | gave_up


def new_conversation(request: str) -> ConversationState:
    return ConversationState(messages=[HumanMessage(request)], request=request, draft=None, problems=[], asked=[],
                             turns=0, decision=None, status=None)


def _render(messages: list[AnyMessage]) -> str:
    return "\n".join(f"{'Usuário' if m.type == 'human' else 'Sistema'}: {m.content}" for m in messages)


def build_conversation_graph(llm=None, taken: Callable[[], set[str]] = set,
                             saver: Callable[[TopicSpec, str], Any] | None = None, checkpointer=None, retry=None):
    """`llm`: com `.invoke` devolvendo TopicSpec. `taken`: slugs que já existem. `saver(spec, request)` grava."""
    if llm is None:
        from tracker.graph import base_llm
        llm = base_llm.with_structured_output(TopicSpec)
    saver = saver or db_saver

    def draft(state: ConversationState) -> dict:
        prompt = TOPIC_SPEC_PROMPT.format(
            request=state["request"], conversation=_render(state["messages"]),
            draft=state["draft"].model_dump_json() if state["draft"] else "(nenhuma)",
            problems="\n".join(f"- {p}" for p in state["problems"]) or "(nenhum)")
        try:
            spec = llm.invoke([SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)])
        except ValidationError as e:  # ficha fora do formato (ex.: pedido vago, entities vazia): vira pergunta
            return {"problems": validation_problems(e)}
        except OutputParserException:  # resposta que nem é JSON: vira pergunta (não reaproveita a ficha antiga)
            spec = None
        if spec is None:
            return {"problems": ["não consegui montar a ficha com a última resposta; pode reformular?"]}
        return {"draft": spec, "problems": []}

    def check(state: ConversationState) -> dict:
        if state["problems"] or state["draft"] is None:  # o draft falhou: os problemas já estão no estado
            return {"problems": state["problems"] or ["não entendi o tópico: de que assunto você quer notícias?"]}
        found = gaps(state["draft"], taken())
        blocking = [g.message for g in found if g.blocking]
        questions = [g for g in found if not g.blocking and g.field not in state["asked"]]
        return {"problems": blocking + [g.message for g in questions],
                "asked": state["asked"] + [g.field for g in questions]}

    def after_check(state: ConversationState) -> str:
        if state["turns"] >= MAX_TURNS:
            return "give_up"
        return "ask" if state["problems"] else "propose"

    def ask(state: ConversationState) -> dict:
        question = "\n".join(state["problems"])
        answer = interrupt({"kind": "question", "text": question})          # <<< pausa: espera o usuário
        return {"messages": [AIMessage(question), HumanMessage(answer)], "turns": state["turns"] + 1}

    def propose(state: ConversationState) -> dict:
        spec = state["draft"]
        text = f"Ficha proposta:\n{spec.model_dump_json(indent=2)}\nGravar? s = sim, n = cancelar, ou escreva a correção."
        answer = str(interrupt({"kind": "confirm", "text": text, "spec": spec.model_dump()})).strip()  # <<< pausa
        word = answer.casefold()
        decision = "approve" if word in YES else "cancel" if word in NO else "correct"
        return {"messages": [AIMessage(text), HumanMessage(answer)], "turns": state["turns"] + 1, "decision": decision}

    def after_propose(state: ConversationState) -> str:  # a aresta condicional que manda (ou não) para o banco
        if state["decision"] == "approve":
            return "save"
        if state["decision"] == "cancel":
            return "cancel"
        return "give_up" if state["turns"] >= MAX_TURNS else "draft"

    def save(state: ConversationState) -> dict:
        try:
            saver(state["draft"], state["request"])
        except IncompleteSpec as e:  # ex.: alguém criou o mesmo slug no meio da conversa
            return {"problems": [g.message for g in e.gaps], "decision": None}
        return {"status": "saved"}

    def after_save(state: ConversationState) -> str:
        if state["status"] == "saved":
            return END
        return "give_up" if state["turns"] >= MAX_TURNS else "ask"

    def cancel(state: ConversationState) -> dict:
        return {"status": "cancelled"}

    def give_up(state: ConversationState) -> dict:
        missing = "; ".join(state["problems"]) or "a sua confirmação"
        return {"status": "gave_up", "messages": [AIMessage(f"Parei depois de {MAX_TURNS} voltas. Faltou: {missing}")]}

    g = StateGraph(ConversationState)
    for name, fn in [("draft", draft), ("check", check), ("ask", ask), ("propose", propose), ("save", save),
                     ("cancel", cancel), ("give_up", give_up)]:
        # erro passageiro (429, timeout) no LLM: nova tentativa com espera (tracker.node_errors)
        g.add_node(name, fn, retry_policy=(retry or retry_policy()) if name == "draft" else None)
    g.add_edge(START, "draft")
    g.add_edge("draft", "check")
    g.add_conditional_edges("check", after_check, ["ask", "propose", "give_up"])
    g.add_edge("ask", "draft")
    g.add_conditional_edges("propose", after_propose, ["save", "cancel", "draft", "give_up"])
    g.add_conditional_edges("save", after_save, [END, "ask", "give_up"])
    g.add_edge("cancel", END)
    g.add_edge("give_up", END)
    return g.compile(checkpointer=checkpointer or MemorySaver(), name="conversation")


def db_saver(spec: TopicSpec, request: str) -> None:
    import psycopg

    from core.db.settings import DbSettings
    from tracker.topic_spec import save_spec
    with psycopg.connect(DbSettings().conninfo("ingestor_rw")) as conn:
        save_spec(conn, spec, approved=True, request=request, origin="conversa")  # approved só chega aqui via "s"
        conn.commit()


def db_taken() -> set[str]:
    import psycopg

    from core.db.settings import DbSettings
    from tracker.topic_spec import taken_slugs
    with psycopg.connect(DbSettings().conninfo("agent_ro")) as conn:
        return taken_slugs(conn)


def run(graph, request: str, reply: Callable[[dict], str], thread_id: str | None = None) -> dict:
    """Roda a conversa até o fim. `reply(payload)` responde a cada interrupt (input() na CLI, lista nos testes)."""
    config = {"configurable": {"thread_id": thread_id or str(uuid.uuid4())}}
    out = graph.invoke(new_conversation(request), config)
    while "__interrupt__" in out:
        out = graph.invoke(Command(resume=reply(out["__interrupt__"][0].value)), config)
    return out


def main() -> None:
    graph = build_conversation_graph(taken=db_taken)

    def ask_user(payload: dict) -> str:
        print("\n" + payload["text"])
        return input("> ")

    out = run(graph, input("Que tópico você quer acompanhar?\n> "), ask_user)
    print({"saved": f"\nGravado: {out['draft'].slug}", "cancelled": "\nCancelado: nada gravado.",
           "gave_up": "\n" + out["messages"][-1].content}[out["status"]])


if __name__ == "__main__":
    main()
