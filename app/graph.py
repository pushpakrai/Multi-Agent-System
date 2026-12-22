# Modified for TripDesk AI: authentication, persistence, testing and workflow updates (2026).
"""Shared LangGraph orchestration and durable checkpoint handling."""
from contextlib import contextmanager
from typing import TypedDict
import sqlite3

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt


class State(TypedDict, total=False):
    question: str
    route: str
    reason: str
    confidence: float
    review_kind: str
    query: str
    results: list
    context: str
    answer: str
    error: str
    usage: dict
    comparison: dict
    compare: bool
    memory: str
    policy_sources: list
    policy_mode: str


APPROVED = "Your request has been approved. No external booking changes have been made."
DECLINED = "Your request was declined. No changes have been made."


def approval(state):
    uncertain = state.get("review_kind") == "uncertain"
    notice = ("The assistant could not determine the intent. No human reviewer is connected. "
              "Please clarify your request or consult the provider." if uncertain
              else "Please review and approve this request.")
    decision = interrupt({"operation": state["question"], "notice": notice,
                          "kind": "uncertain" if uncertain else "action"})
    if uncertain:
        return {"answer": "Review closed. Please clarify your request or contact the provider."}
    return {"answer": APPROVED if decision is True else DECLINED}


@contextmanager
def checkpoint_store(settings):
    if settings.checkpoint_dsn:
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg_pool import ConnectionPool
        from psycopg.rows import dict_row
        with ConnectionPool(settings.checkpoint_dsn, min_size=1, max_size=5,
                            kwargs={"autocommit": True, "prepare_threshold": 0, "row_factory": dict_row}) as pool:
            pool.wait(timeout=15)
            saver = PostgresSaver(pool)
            saver.setup()
            yield saver
    else:
        from langgraph.checkpoint.sqlite import SqliteSaver
        connection = sqlite3.connect(settings.data_dir / "checkpoints.db", check_same_thread=False)
        try:
            saver = SqliteSaver(connection)
            saver.setup()
            yield saver
        finally:
            connection.close()


def build_graph(settings, checkpointer):
    if settings.mode == "demo":
        from app import demo as nodes
    else:
        from app import agents as nodes

    graph = StateGraph(State)
    for name in ("supervisor", "support", "booking", "research", "response"):
        if name == "booking" and settings.mode == "live":
            def booking_node(state):
                from app.settings import model_provider
                return nodes.booking(state, semantic=settings.semantic_policy_search and model_provider() == "openai")
            graph.add_node(name, booking_node)
        else:
            graph.add_node(name, getattr(nodes, name))
    graph.add_node("approval", approval)
    graph.add_edge(START, "supervisor")
    graph.add_conditional_edges("supervisor", lambda s: s["route"],
                                {r: r for r in ("support", "booking", "research", "approval")})
    for name in ("support", "booking", "research"):
        graph.add_edge(name, "response")
    graph.add_edge("response", END)
    graph.add_edge("approval", END)
    return graph.compile(checkpointer=checkpointer)


def thread_config(user_id):
    return {"configurable": {"thread_id": user_id}}


def pending_approval(workflow, user_id):
    snapshot = workflow.get_state(thread_config(user_id))
    for task in snapshot.tasks:
        for pending in task.interrupts:
            if isinstance(pending.value, dict):
                return {"route": "approval", "approval_id": pending.id, "approval": pending.value}
    return None


def fresh_state(question, compare=False, memory=""):
    return {"question": question, "compare": compare, "memory": memory, "results": [],
            "context": "", "query": "", "error": "", "comparison": {}, "usage": {},
            "answer": "", "route": "", "reason": "", "confidence": -1.0, "review_kind": "", "policy_sources": [], "policy_mode": ""}
