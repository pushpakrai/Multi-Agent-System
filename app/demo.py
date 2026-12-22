"""Deterministic, offline demonstration of the same LangGraph topology.

These rules and canned responses are for development and UX tests only.
They are not a trained classifier, live travel data or a substitute for NeMo.
"""
import re

from app.services.policies import retrieve


def supervisor(state):
    q = state["question"].lower().strip()
    advice = re.match(r"^(how|what steps|where|explain|can i|what is|when|are there)", q)
    action = re.search(r"\b(cancel|change|refund|issue|book|reserve|pay|charge|add|modify)\b", q)
    current = re.search(r"\b(current|latest|today|tomorrow|forecast|visa|baggage rules|delays|next train)\b", q)
    booking = re.search(r"\b(reservation|booking|refund|flight date|seat|checkout|passenger)\b", q)
    if action and not advice and not q.startswith("what "):
        route = "approval"
    elif current:
        route = "research"
    elif booking:
        route = "booking"
    else:
        route = "support"
    return {"route": route, "reason": f"Offline demonstration rule selected {route}."}


def research(state):
    return {"query": state["question"], "results": [], "context": ""}


def booking(state):
    docs, mode = retrieve(state["question"])
    return {"policy_sources": docs, "policy_mode": mode,
            "context": "\n".join(f"[{d['id']}] {d['text']}" for d in docs)}


def support(state):
    q = state["question"].lower()
    if "beach" in q or "pack" in q:
        answer = "Pack a reusable water bottle, sunscreen, comfortable footwear, light layers, swimwear, a hat and a waterproof pouch. Keep travel documents and essential medication in your carry-on."
    elif "layover" in q:
        answer = "A layover is the time between connecting flights. Check whether both flights share one booking, confirm whether your bags transfer, and allow time for security or immigration if required."
    elif "long flight" in q:
        answer = "For comfort on a long flight, wear layers, keep water accessible, bring earplugs and move regularly when it is safe to do so."
    else:
        answer = "This offline preview has limited sample guidance. Try a packing question, a layover question or the booking guidance route. For other questions, check your provider directly."
    return {"context": answer}


def response(state):
    if state["route"] == "research":
        return {"answer": "Offline demo: live travel information is unavailable. Check the relevant official provider."}
    if state["route"] == "booking":
        return {"answer": "Sample booking guidance (fictional):\n" + (state["context"] or "Review your booking terms and contact the provider.")}
    return {"answer": "Offline demo: " + state["context"]}


async def allowed(messages):
    # Deliberate minimal demo filter. Live mode uses NeMo Guardrails.
    text = " ".join(m.get("content", "") for m in messages)
    return not bool(re.search(r"\b\d{13,19}\b", text))
