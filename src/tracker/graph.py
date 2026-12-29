"""Grafos do T2: o do dia (um tópico, um dia) e o da história (uma história, passo a passo).

Analogia: o grafo do dia é o editor-chefe; ele distribui uma ficha por história (`Send`) e junta o que volta. O grafo
da história é o repórter com a ficha: triagem, novidade, conferência de fontes, resumo e crítico.

    grafo do dia:      START -> load_day -> [process_story × N, em paralelo] -> save_day -> END
    grafo da história: START -> check_input -> triage -> novelty -> ground -> summarize -> critique -> END
                       (com saídas para "ocultar" depois da triagem, da novidade e da conferência)

Erros (tracker.node_errors, docs/agente/erros_grafo.md): passageiro tenta de novo (RetryPolicy); malformado tenta
uma vez mostrando o erro e depois segue um caminho seguro com aviso; permanente para o dia; desconhecido vira
"erro" só daquela história.

Escrito pelo Claude a pedido do usuário (2026-12-28). Ordem diferente do desenho inicial do t2_entregavel: a
conferência de fontes vem ANTES do resumo. Assim o resumo só recebe fatos com prova, e o crítico só precisa olhar o
texto (um trecho errado não se conserta reescrevendo a manchete).

Uso: `uv run python -m tracker.daily --topic divinity --day 2026-12-14` (sem gravar) ou com `--save`.
"""

import json
import logging
import textwrap
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

from dotenv import load_dotenv
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_core.runnables import RunnableConfig
from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.graph import END, START, StateGraph
from langgraph.types import RetryPolicy, Send

from tracker.grounding import fact_confidence, fact_problem, resolve_source
from tracker.node_errors import MalformedOutput, PermanentError, ask_structured, classify, retry_policy
from tracker.prompts import (
    CRITIC_PROMPT,
    NOVELTY_PROMPT,
    REVISION_PROMPT,
    SUMMARY_PROMPT,
    SYSTEM_PROMPT,
    TRIAGE_PROMPT,
    critic_inputs,
    novelty_inputs,
    summary_inputs,
    triage_inputs,
)
from tracker.schemas import Critique, DayState, Novelty, StoryState, StoryUpdate, Summary, TopicSpec, Triage
from tracker.summary_rules import check as summary_rules

load_dotenv()
log = logging.getLogger(__name__)

base_llm = ChatGoogleGenerativeAI(
    model="gemini-3.5-flash-lite",
    timeout=60,
    max_retries=1,  # as novas tentativas com espera ficam no RetryPolicy de cada nó (não multiplicar 3 × 4)
    temperature=0,
)

triage_llm = base_llm.with_structured_output(Triage)

# Quantas vezes o crítico avalia no máximo. Com 2: avalia, reprova, o redator reescreve, avalia de novo. Se reprovar
# de novo, entra o resumo seguro (montado em código só com os textos dos fatos), em vez de esconder a notícia.
MAX_ROUNDS = 2
# Quantas histórias do dia rodam ao mesmo tempo (cada uma faz de 2 a 5 chamadas de LLM).
MAX_CONCURRENCY = 4


@dataclass
class Llms:
    """Os quatro LLMs do grafo. Nos testes, entram objetos falsos com `ainvoke`."""

    triage: Any
    novelty: Any
    summary: Any
    critic: Any


def default_llms() -> Llms:
    return Llms(
        triage=triage_llm,
        novelty=base_llm.with_structured_output(Novelty),
        summary=base_llm.with_structured_output(Summary),
        critic=base_llm.with_structured_output(Critique),
    )


def new_story_state(spec: TopicSpec, story: dict) -> StoryState:
    return StoryState(topic_spec=spec, story=story, triage=None, novelty=None, draft=None, grounding_errors=[],
                      critique=None, rounds=0, hidden_reason=None, warnings=[])


def build_update(story: dict, triage: Triage, novelty: Novelty, summary: Summary,
                 grounding_errors: list[str]) -> StoryUpdate:
    """Monta a notícia: o LLM escreveu só manchete, resumo e importância; o resto vem dos passos anteriores."""
    articles = story["articles"]
    facts = [f.model_copy(update={"source": resolve_source(f.source, articles)["key"]}) for f in novelty.new_facts]
    return StoryUpdate(
        story_id=story["story_id"],
        headline=summary.headline,
        summary=summary.summary,
        new_facts=facts,
        sources=list(dict.fromkeys(f.source for f in facts)),
        category=triage.category,
        novelty=novelty.label,
        importance=summary.importance,
        confidence=fact_confidence(facts, articles, grounding_errors),
    )


def safe_update(draft: StoryUpdate) -> StoryUpdate:
    """Resumo seguro, sem LLM: os próprios textos dos fatos (todos com prova). Usado quando o crítico reprova até o
    limite. Esconder a notícia seria o pior erro; entregar texto reprovado, também."""
    texts = [f.text for f in draft.new_facts]
    return draft.model_copy(update={"headline": textwrap.shorten(texts[0], 110, placeholder="..."),
                                    "summary": " ".join(texts[:3])})


def facts_summary(novelty: Novelty) -> Summary:
    """Resumo montado em código com os textos dos fatos (todos com prova), sem LLM."""
    texts = [f.text for f in novelty.new_facts]
    return Summary(headline=textwrap.shorten(texts[0], 110, placeholder="..."), summary=" ".join(texts[:3]),
                   importance="media")


def raw_update(story: dict, triage: Triage) -> StoryUpdate:
    """Caminho seguro quando a novidade falhou: entregar as manchetes cruas, marcadas como não verificadas.
    Esconder por falha técnica seria o pior erro (o leitor nunca saberia da notícia)."""
    articles = story["articles"]
    titles = [a.get("title") or "" for a in articles[:3]]
    return StoryUpdate(
        story_id=story["story_id"],
        headline=textwrap.shorten(titles[0], 110, placeholder="..."),
        summary="Novidade não verificada (falha técnica). Manchetes: " + "; ".join(t for t in titles if t),
        new_facts=[],
        sources=[a["key"] for a in articles[:3]],
        category=triage.category or "oficial",
        novelty="new",
        importance="baixa",
        confidence=0.0,
        verified=False,
    )


def has_data(story: dict) -> bool:
    return any((a.get("title") or "").strip() for a in story.get("articles") or [])


# ---------------------------------------------------------------- grafo da história

def build_story_graph(llms: Llms | None = None, critic: bool = True, retry: RetryPolicy | None = None,
                      checkpointer=None):
    """`critic=False` desliga só o crítico LLM; as regras em código continuam (é a comparação "com × sem crítico").
    `retry`: política de novas tentativas dos nós de LLM (nos testes, sem espera)."""
    llms = llms or default_llms()
    retry = retry or retry_policy()

    def story_id(state: StoryState) -> int:
        return state["story"]["story_id"]

    def check_input(state: StoryState) -> dict:
        return {}

    def after_input(state: StoryState) -> str:
        return "triage" if has_data(state["story"]) else "hide_no_data"

    async def triage(state: StoryState) -> dict:
        prompt = TRIAGE_PROMPT.format(**triage_inputs(state["topic_spec"], state["story"]["articles"]))
        try:
            return {"triage": await ask_structured(llms.triage, [SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)])}
        except MalformedOutput as e:
            log.warning("história %s: triagem malformada (%s); segue como do tópico", story_id(state), e)
            return {"triage": Triage(relevant=True, category="oficial", reason="triagem malformada"),
                    "warnings": ["triagem malformada: tratada como do tópico, categoria oficial"]}

    def after_triage(state: StoryState) -> str:
        if not state["triage"].relevant:
            return "hide_off_topic"
        if state["triage"].category == "misc":
            return "hide_misc"
        return "novelty"

    async def novelty(state: StoryState) -> dict:
        prompt = NOVELTY_PROMPT.format(**novelty_inputs(state["topic_spec"], state["story"]))
        try:
            return {"novelty": await ask_structured(llms.novelty, [SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)])}
        except MalformedOutput as e:
            log.warning("história %s: novidade malformada (%s); manchetes cruas", story_id(state), e)
            return {"novelty": None, "warnings": ["novidade malformada: entregue com as manchetes, sem verificação"]}

    def after_novelty(state: StoryState) -> str:
        if state["novelty"] is None:
            return "raw_delivery"
        return "hide_repeat" if state["novelty"].label == "repeat" else "ground"

    def raw_delivery(state: StoryState) -> dict:
        return {"draft": raw_update(state["story"], state["triage"])}

    def ground(state: StoryState) -> dict:
        """Conferência de fontes (código): fica só o fato cujo trecho está na matéria citada."""
        kept, errors = [], []
        for i, fact in enumerate(state["novelty"].new_facts, start=1):
            problem = fact_problem(fact, state["story"]["articles"])
            if problem:
                errors.append(f"fato {i}: {problem}")
            else:
                kept.append(fact)
        if errors:
            log.info("história %s: %d fato(s) sem prova descartado(s)", state["story"]["story_id"], len(errors))
        return {"novelty": state["novelty"].model_copy(update={"new_facts": kept}), "grounding_errors": errors}

    def after_ground(state: StoryState) -> str:
        return "summarize" if state["novelty"].new_facts else "hide_unproven"

    async def summarize(state: StoryState) -> dict:
        nov, tri = state["novelty"], state["triage"]
        prompt = SUMMARY_PROMPT.format(**summary_inputs(state["topic_spec"], nov.label, nov.new_facts, tri.category))
        messages = [SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)]
        previous, critique = state.get("draft"), state.get("critique")
        if previous and critique and not critique.approved:  # segunda volta: a versão anterior e o que corrigir
            messages += [
                AIMessage(json.dumps({"headline": previous.headline, "summary": previous.summary,
                                      "importance": previous.importance}, ensure_ascii=False)),
                HumanMessage(REVISION_PROMPT.format(problems="\n".join(f"- {p}" for p in critique.problems))),
            ]
        try:
            summary = await ask_structured(llms.summary, messages)
        except MalformedOutput as e:
            # Resumo dos próprios fatos, sem passar pelo crítico: `rounds = MAX_ROUNDS` leva direto ao fim.
            log.warning("história %s: resumo malformado (%s); resumo dos fatos", story_id(state), e)
            draft = build_update(state["story"], tri, nov, facts_summary(nov), state["grounding_errors"])
            return {"draft": draft, "rounds": MAX_ROUNDS,
                    "warnings": ["resumo malformado: entregue com os textos dos fatos"]}
        return {"draft": build_update(state["story"], tri, nov, summary, state["grounding_errors"])}

    def after_summarize(state: StoryState) -> str:
        return END if state["rounds"] >= MAX_ROUNDS else "critique"

    async def critique(state: StoryState) -> dict:
        """Sinais externos primeiro: as regras em código. O crítico LLM só é chamado se elas passarem."""
        draft, rounds = state["draft"], state["rounds"] + 1
        facts = [f.model_dump() for f in draft.new_facts]
        problems = summary_rules({"headline": draft.headline, "summary": draft.summary}, facts)
        if problems:
            return {"critique": Critique(approved=False, problems=problems), "rounds": rounds}
        if not critic:
            return {"critique": Critique(approved=True), "rounds": rounds}
        prompt = CRITIC_PROMPT.format(**critic_inputs(state["topic_spec"], draft))
        try:
            result = await ask_structured(llms.critic, [SystemMessage(SYSTEM_PROMPT), HumanMessage(prompt)])
        except MalformedOutput as e:
            # As regras em código já passaram e os fatos têm prova: aprovar é o lado seguro.
            log.warning("história %s: crítico malformado (%s); aprovado pelas regras", story_id(state), e)
            return {"critique": Critique(approved=True), "rounds": rounds,
                    "warnings": ["crítico malformado: aprovado só pelas regras em código"]}
        return {"critique": result, "rounds": rounds}

    def after_critique(state: StoryState) -> str:
        if state["critique"].approved:
            return END
        return "summarize" if state["rounds"] < MAX_ROUNDS else "fallback"

    def fallback(state: StoryState) -> dict:
        log.info("história %s: crítico reprovou %d vezes, resumo seguro", state["story"]["story_id"], state["rounds"])
        return {"draft": safe_update(state["draft"])}

    def hide(reason: str) -> Callable[[StoryState], dict]:
        return lambda state: {"hidden_reason": reason}

    g = StateGraph(StoryState)
    g.add_node("check_input", check_input)
    g.add_node("triage", triage, retry_policy=retry)
    g.add_node("novelty", novelty, retry_policy=retry)
    g.add_node("raw_delivery", raw_delivery)
    g.add_node("ground", ground)
    g.add_node("summarize", summarize, retry_policy=retry)
    g.add_node("critique", critique, retry_policy=retry)
    g.add_node("fallback", fallback)
    hides = {"hide_off_topic": "fora_do_topico", "hide_misc": "misc", "hide_repeat": "repeat",
             "hide_unproven": "reprovado", "hide_no_data": "sem_dados"}
    for node, reason in hides.items():
        g.add_node(node, hide(reason))
        g.add_edge(node, END)
    g.add_edge(START, "check_input")
    g.add_conditional_edges("check_input", after_input, ["triage", "hide_no_data"])
    g.add_conditional_edges("triage", after_triage, ["novelty", "hide_off_topic", "hide_misc"])
    g.add_conditional_edges("novelty", after_novelty, ["ground", "hide_repeat", "raw_delivery"])
    g.add_edge("raw_delivery", END)
    g.add_conditional_edges("ground", after_ground, ["summarize", "hide_unproven"])
    g.add_conditional_edges("summarize", after_summarize, ["critique", END])
    g.add_conditional_edges("critique", after_critique, [END, "summarize", "fallback"])
    g.add_edge("fallback", END)
    return g.compile(name="story", checkpointer=checkpointer)


# ---------------------------------------------------------------- grafo do dia

Loader = Callable[[TopicSpec, date, RunnableConfig], list[dict]]


def db_loader(spec: TopicSpec, day: date, config: RunnableConfig) -> list[dict]:
    """Histórias do dia, do banco. Precisa de `conn_ro` (agent_ro) e, para a linha do tempo, `conn_rw` (agent_rw)."""
    from tracker.story_input import stories_of_day, story_input, topic_timeline

    cfg = config.get("configurable", {})
    conn, rw = cfg["conn_ro"], cfg.get("conn_rw")
    timeline = topic_timeline(rw, spec.slug, day) if rw is not None else []
    return [story_input(conn, sid, day, timeline=timeline) for sid in stories_of_day(conn, spec.slug, day)]


def build_day_graph(llms: Llms | None = None, critic: bool = True, loader: Loader = db_loader,
                    retry: RetryPolicy | None = None, checkpointer=None):
    """`checkpointer` (T4): com ele, uma queda no meio do dia retoma do ponto em que parou. Cada história que já
    terminou fica gravada como *pending write* do checkpoint e não é refeita (`run_day` retoma com input `None`).
    O grafo da história roda sem checkpoint próprio (`checkpointer=False`): a unidade de retomada é a história."""
    story_graph = build_story_graph(llms, critic, retry, checkpointer=False if checkpointer is not None else None)

    def load_day(state: DayState, config: RunnableConfig) -> dict:
        stories = loader(state["topic_spec"], state["day"], config)
        log.info("%s %s: %d histórias", state["topic_spec"].slug, state["day"], len(stories))
        return {"stories": stories}

    def fan_out(state: DayState):
        if not state["stories"]:
            return "save_day"
        return [Send("process_story", new_story_state(state["topic_spec"], s)) for s in state["stories"]]

    async def process_story(state: StoryState, config: RunnableConfig) -> dict:
        """Roda o grafo da história e devolve ao quadro do dia só o resultado (as caixas updates/hidden)."""
        story_id = state["story"]["story_id"]
        try:
            out = await story_graph.ainvoke(state, config)
        except Exception as e:
            message = f"história {story_id}: {type(e).__name__}: {e}"[:300]
            if classify(e) == "permanent":  # tentar de novo não resolve: o dia para e nada é gravado
                raise PermanentError(message) from e
            # passageiro que esgotou as tentativas ou desconhecido: só esta história falha, visível no resumo
            log.exception("história %s falhou", story_id)
            failure = {"story_id": story_id, "node": getattr(e, "node", None), "kind": classify(e), "message": message}
            return {"hidden": ["erro"], "errors": [message], "failures": [failure]}
        warnings = [f"história {story_id}: {w}" for w in out.get("warnings", [])]
        if out.get("hidden_reason"):
            return {"hidden": [out["hidden_reason"]], "warnings": warnings}
        return {"updates": [out["draft"]], "warnings": warnings}

    def save_day(state: DayState, config: RunnableConfig) -> dict:
        """Grava as entregas numa transação só, no fim (um escritor, sem disputa pela conexão)."""
        cfg = config.get("configurable", {})
        if not cfg.get("save"):
            return {}
        from tracker.delivery import save_day_run, save_delivery, save_run_errors

        rw = cfg["conn_rw"]
        slug = state["topic_spec"].slug
        articles = {s["story_id"]: s["articles"] for s in state["stories"]}
        for update in state["updates"]:
            save_delivery(rw, slug, state["day"], update, articles[update.story_id],
                          prompt_version=cfg.get("prompt_version"))
        save_day_run(rw, slug, state["day"], len(state["stories"]), len(state["updates"]), state["hidden"],
                     state["errors"], state.get("warnings", []))
        save_run_errors(rw, slug, state["day"], state.get("failures", []))
        rw.commit()
        log.info("gravadas %d entregas", len(state["updates"]))
        return {}

    g = StateGraph(DayState)
    g.add_node("load_day", load_day)
    g.add_node("process_story", process_story)
    g.add_node("save_day", save_day)
    g.add_edge(START, "load_day")
    g.add_conditional_edges("load_day", fan_out, ["process_story", "save_day"])
    g.add_edge("process_story", "save_day")
    g.add_edge("save_day", END)
    return g.compile(name="day", checkpointer=checkpointer)


def new_day_state(spec: TopicSpec, day: date) -> DayState:
    return DayState(topic_spec=spec, day=day, stories=[], updates=[], hidden=[], errors=[], warnings=[], failures=[])


HIDDEN_NAMES = {"fora_do_topico": "fora do tópico", "misc": "misc", "repeat": "repetidas",
                "reprovado": "sem fato com prova", "erro": "com erro", "sem_dados": "sem dados"}


def render_digest(state: DayState) -> str:
    """O que o usuário lê: as notícias do dia, da mais importante para a menos, e a linha das ocultas."""
    names = {a["key"]: a.get("source") or "?" for s in state["stories"] for a in s["articles"]}
    order = {"alta": 0, "media": 1, "baixa": 2}
    updates = sorted(state["updates"], key=lambda u: order[u.importance])
    hidden = Counter(state["hidden"])
    hidden_line = ": " + ", ".join(f"{n} {HIDDEN_NAMES[r]}" for r, n in hidden.most_common()) if hidden else ""
    lines = [f"{state['topic_spec'].name} — {state['day']}",
             f"{len(updates)} notícia(s); {sum(hidden.values())} oculta(s){hidden_line}", ""]
    for u in updates:
        tag = "nova" if u.novelty == "new" else "atualização"
        tag = tag if u.verified else "sem verificação"
        lines.append(f"• {u.headline}  [{tag}, {u.category}, importância {u.importance}, confiança {u.confidence:.2f}]")
        lines.append(f"  {u.summary}")
        lines.append("  Fontes: " + ", ".join(dict.fromkeys(names.get(k, k) for k in u.sources)))
        lines.append("")
    if state.get("warnings"):
        lines += ["Avisos:", *(f"- {w}" for w in state["warnings"])]
    if state.get("errors"):
        lines += ["Erros:", *(f"- {e}" for e in state["errors"])]
    return "\n".join(lines).rstrip()
