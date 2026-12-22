# Modified for TripDesk AI: authentication, persistence, testing and workflow updates (2026).
"""TripDesk API, authenticated browser sessions and durable approval workflow."""
import asyncio
from contextlib import asynccontextmanager
from dataclasses import replace
import hmac
import logging
import os
import re
import time
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from langgraph.types import Command
from langgraph.checkpoint.memory import InMemorySaver
from pydantic import BaseModel, Field, StrictBool, field_validator

from app.auth import COOKIE, DUMMY_HASH, authenticate, hash_password, issue, verify_password
from app.graph import APPROVED, DECLINED, build_graph, checkpoint_store, fresh_state, pending_approval, thread_config
from app.settings import ROOT, Settings, model_provider, model_configured
from app.services.gemini import GeminiBlocked
from app.store import Store

logger = logging.getLogger(__name__)


class Credentials(BaseModel):
    username: str = Field(min_length=3, max_length=120, pattern=r"^[a-zA-Z0-9_.+\-]+(@[a-zA-Z0-9.\-]+)?$")
    password: str = Field(min_length=12, max_length=128)

    @field_validator("username", mode="before")
    @classmethod
    def normalize_username(cls, value):
        return value.strip().lower() if isinstance(value, str) else value


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    compare: bool = False


class PreviewRequest(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    approved: StrictBool | None = None


class ApprovalRequest(BaseModel):
    approved: StrictBool
    approval_id: str = Field(min_length=1, max_length=256)


def require_json_origin(request: Request):
    """Protect cookie-authenticated mutations from cross-origin browser forms."""
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        raise HTTPException(415, "Use application/json.")
    origin = request.headers.get("origin")
    expected_origin = request.app.state.settings.public_origin or f"{request.url.scheme}://{request.url.netloc}"
    if origin and origin != expected_origin:
        raise HTTPException(403, "Cross-origin request refused.")


def limited(store, key, limit, seconds):
    if not store.allow(key, limit, seconds):
        raise HTTPException(429, "Too many requests. Try again later.", headers={"Retry-After": str(seconds)})


def client_key(request):
    return request.client.host if request.client else "unknown"


def set_session(response, settings, token):
    response.set_cookie(COOKIE, token, httponly=True, secure=settings.secure_cookies,
                        samesite="strict", path="/", max_age=settings.session_seconds)


async def safety(settings, messages):
    if settings.mode == "demo":
        from app.demo import allowed
    elif model_provider() == "gemini":
        # Gemini applies provider safety thresholds on each generation. Local
        # checks also prevent payment-style numbers from being sent or returned.
        return not bool(re.search(r"(?<!\d)(?:\d[ -]?){13,19}(?!\d)",
                                  "\n".join(m.get("content", "") for m in messages)))
    elif settings.safety_backend == "nemo":
        from app.services.safety import allowed
    else:
        from app.services.moderation import allowed
    return await allowed(messages)


async def recall_memory(settings, store, user_id, question):
    history = await asyncio.to_thread(store.history, user_id, 4)
    local = "\n".join(f"User: {r['question']}\nAssistant: {r['reply'].get('answer', '')}" for r in history)
    if settings.mode == "live" and model_provider() == "openai" and os.getenv("PINECONE_API_KEY", "").strip():
        try:
            from app.services.memory import recall
            remote = await asyncio.to_thread(recall, user_id, question)
            return (remote + "\n" + local)[-12000:]
        except Exception:
            logger.warning("Semantic recall unavailable; using local history.")
    return local[-12000:]


def source_url(value):
    try:
        candidate = urlsplit(str(value))
        return str(value)[:2048] if candidate.scheme in {"https", "http"} and candidate.hostname and not candidate.username and not candidate.password else ""
    except ValueError:
        return ""


def sources(result):
    records = []
    for i, item in enumerate(result.get("results") or [], 1):
        url = source_url(item.get("url", ""))
        if url:
            records.append({"id": str(i), "title": str(item.get("title") or "Untitled")[:240],
                            "url": url, "published": str(item.get("published_date") or item.get("publishedDate") or item.get("published_at") or "")[:80]})
    return records


def checked_citations(answer, result):
    if result.get("route") != "research" or not result.get("results"):
        return answer
    # Check existence of numbered references, not factual entailment.
    cited = set(re.findall(r"\[(\d+)\]", answer))
    valid = {item["id"] for item in sources(result)}
    if not cited or not cited.issubset(valid):
        return "I could not validate the source references. Please check the relevant official provider directly."
    return answer


async def complete(settings, store, user_id, result, elapsed):
    question = result["question"]
    answer = checked_citations(str(result.get("answer") or ""), result)
    trusted = result.get("route") == "approval" and answer in {APPROVED, DECLINED, "Review closed. Please clarify your request or contact the provider."}
    messages = [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]
    if not trusted and not await safety(settings, messages):
        reply = {"answer": "Response blocked by safety policy.", "route": "guardrails",
                 "mode": settings.mode}
    else:
        # Do not expose raw search excerpts, model state or retrieved private memory.
        reply = {
            "answer": answer,
            "route": result["route"],
            "mode": settings.mode,
            "sources": sources(result),
            "policy_sources": [{"id": p["id"], "title": p["title"]} for p in result.get("policy_sources", [])],
            "policy_mode": result.get("policy_mode") or "",
            "usage": result.get("usage") or {},
            "elapsed_ms": elapsed,
            "guardrails": "demo filter" if settings.mode == "demo" else ("Gemini safety settings + local payment filter" if model_provider() == "gemini" else ("NeMo passed" if settings.safety_backend == "nemo" else "Moderation passed")),
            "decision_audit": {"route": result.get("route"), "confidence": result.get("confidence", -1),
                               "review_required": result.get("route") == "approval",
                               "review_kind": result.get("review_kind") or ("action" if result.get("route") == "approval" else None),
                               "source_count": len(sources(result))},
        }
        comparison = result.get("comparison") or {}
        if comparison.get("full_answer"):
            full = checked_citations(str(comparison["full_answer"]), result)
            if await safety(settings, [messages[0], {"role": "assistant", "content": full}]):
                reply["comparison"] = {"full_answer": full, "full_usage": comparison.get("full_usage") or {},
                                       "highlights_usage": comparison.get("highlights_usage") or {}}
        if result.get("error"):
            reply["search_status"] = "unavailable"
    reply["memory_status"] = "local"
    if settings.mode == "live" and model_provider() == "openai" and reply["route"] != "guardrails" and os.getenv("PINECONE_API_KEY", "").strip():
        try:
            from app.services.memory import remember
            await asyncio.to_thread(remember, user_id, question, answer)
            reply["memory_status"] = "semantic + local"
        except Exception:
            logger.warning("Semantic memory write unavailable; local history retained.")
    await asyncio.to_thread(store.add_turn, user_id, question, reply)
    return reply


def create_app(settings: Settings | None = None):
    @asynccontextmanager
    async def lifespan(app):
        cfg = settings or Settings.from_env()
        cfg.data_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        app.state.settings = cfg
        app.state.store = Store(cfg.data_dir / "accounts.db")
        # Fixed stripes avoid an ever-growing lock dictionary. Run one API worker.
        app.state.locks = [asyncio.Lock() for _ in range(64)]
        # Keep the checkpointer alive for all graph invocations.
        with checkpoint_store(cfg) as saver:
            app.state.workflow = build_graph(cfg, saver)
            yield

    api = FastAPI(title="TripDesk AI", version="2.0", lifespan=lifespan)
    api.mount("/static", StaticFiles(directory=ROOT / "app/static"), name="static")
    templates = Jinja2Templates(directory=ROOT / "app/templates")

    @api.exception_handler(RequestValidationError)
    async def invalid_input(request, exc):
        # Never echo submitted credentials or private chat text in validation errors.
        fields = {str(e["loc"][-1]) for e in exc.errors() if e.get("loc")}
        if "password" in fields:
            message = "Use a password between 12 and 128 characters."
        elif "username" in fields:
            message = "Use a username or email (3–120 characters, no spaces)."
        else:
            message = "Please check your input and try again."
        return JSONResponse({"detail": message}, status_code=422)

    @api.middleware("http")
    async def privacy_headers(request, call_next):
        size = request.headers.get("content-length")
        if request.method == "POST" and size and size.isdecimal() and int(size) > 32768:
            return JSONResponse({"detail": "Request is too large."}, status_code=413)
        response = await call_next(request)
        if request.url.path.startswith(("/api/", "/static/")) or request.url.path == "/":
            response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        if request.url.path not in {"/docs", "/redoc"}:
            response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        return response

    @api.head("/", include_in_schema=False)
    def home_probe():
        return Response(status_code=200)

    @api.get("/")
    def home(request: Request):
        return templates.TemplateResponse(request=request, name="index.html", context={"mode": request.app.state.settings.mode})

    @api.get("/health")
    def health(request: Request):
        cfg = request.app.state.settings
        return {"status": "ok", "mode": cfg.mode,
                "capabilities": {"model_configured": cfg.mode == "live" and model_configured(),
                                 "provider": model_provider() if cfg.mode == "live" else "offline",
                                 "web_search_configured": cfg.mode == "live" and bool(os.getenv("ATEVE_API_KEY", "").strip()),
                                 "semantic_memory_configured": cfg.mode == "live" and model_provider() == "openai" and bool(os.getenv("PINECONE_API_KEY", "").strip())},
                "registration_enabled": cfg.allow_registration, "guest_preview": True}

    @api.post("/api/preview", dependencies=[Depends(require_json_origin)])
    async def preview(body: PreviewRequest, request: Request):
        """Cost-free, stateless demo; never use provider credentials or account history."""
        state = request.app.state
        await asyncio.to_thread(limited, state.store, f"preview:{client_key(request)}", 15, 60)
        await asyncio.to_thread(limited, state.store, "preview-global", 120, 60)
        cfg = replace(state.settings, mode="demo", semantic_policy_search=False)
        question = body.question.strip()
        if not question or not await safety(cfg, [{"role": "user", "content": question}]):
            return {"route": "guardrails", "mode": "demo", "answer": "Request blocked by demo safety filter."}
        started = time.perf_counter()

        def run():
            # Each request uses an isolated, short-lived checkpoint store.
            workflow = build_graph(cfg, InMemorySaver())
            uid = uuid4().hex
            config = thread_config(uid)
            result = workflow.invoke(fresh_state(question), config)
            pending = pending_approval(workflow, uid)
            if body.approved is not None:
                if pending is None:
                    raise HTTPException(409, "This question does not require a simulated approval.")
                result = workflow.invoke(Command(resume=body.approved), config)
                pending = None
            return result, pending

        try:
            result, pending = await asyncio.to_thread(run)
        except HTTPException:
            raise
        except Exception as exc:
            logger.error("Guest preview failed (%s)", type(exc).__name__)
            raise HTTPException(503, "Preview temporarily unavailable. Please try again.") from None
        audit = {"route": result["route"], "confidence": result.get("confidence", -1),
                 "review_required": result["route"] == "approval", "source_count": 0}
        if pending:
            # No durable approval token is issued; decisions rerun the demo question.
            return {"route": "approval", "approval": pending["approval"], "mode": "demo",
                    "decision_audit": audit}
        answer = str(result.get("answer") or "")
        if not await safety(cfg, [{"role": "assistant", "content": answer}]):
            return {"route": "guardrails", "mode": "demo", "answer": "Response blocked by demo safety filter."}
        return {"answer": answer, "route": result["route"], "mode": "demo", "sources": [],
                "policy_sources": [{"id": p["id"], "title": p["title"]} for p in result.get("policy_sources", [])],
                "policy_mode": result.get("policy_mode") or "", "guardrails": "demo filter",
                "memory_status": "not retained (guest preview)", "decision_audit": audit,
                "elapsed_ms": round((time.perf_counter() - started) * 1000)}

    @api.post("/api/register", dependencies=[Depends(require_json_origin)], status_code=201)
    def register(body: Credentials, request: Request, response: Response):
        cfg, store = request.app.state.settings, request.app.state.store
        if not cfg.allow_registration:
            raise HTTPException(403, "Registration is disabled.")
        limited(store, f"register:{client_key(request)}", 5, 300)
        username = body.username.lower()
        uid = uuid4().hex
        if not store.create_account(uid, username, hash_password(body.password)):
            raise HTTPException(409, "Username is unavailable.")
        set_session(response, cfg, issue(store, cfg, uid))
        return {"username": username, "mode": cfg.mode}

    @api.post("/api/login", dependencies=[Depends(require_json_origin)])
    def login(body: Credentials, request: Request, response: Response):
        cfg, store = request.app.state.settings, request.app.state.store
        username = body.username.lower()
        limited(store, f"login-ip:{client_key(request)}", 10, 300)
        limited(store, f"login-user:{username}", 8, 300)
        account = store.account(username)
        valid = verify_password(body.password, account["password_hash"] if account else DUMMY_HASH)
        if not valid or account is None:
            raise HTTPException(401, "Invalid username or password.")
        set_session(response, cfg, issue(store, cfg, account["id"]))
        return {"username": username, "mode": cfg.mode}

    @api.post("/api/logout", dependencies=[Depends(require_json_origin)])
    def logout(request: Request, response: Response, auth=Depends(authenticate)):
        _, jti = auth
        request.app.state.store.revoke(jti)
        response.delete_cookie(COOKIE, path="/", httponly=True, samesite="strict",
                               secure=request.app.state.settings.secure_cookies)
        return {"signed_out": True}

    @api.get("/api/session")
    async def session(request: Request, auth=Depends(authenticate)):
        user, _ = auth
        state = request.app.state
        uid = user["id"]
        async with state.locks[int(uid[:8], 16) % 64]:
            pending = await asyncio.to_thread(pending_approval, state.workflow, uid)
            history = await asyncio.to_thread(state.store.history, uid)
        return {"username": user["username"], "mode": state.settings.mode, "pending": pending, "history": history}

    @api.post("/api/chat", dependencies=[Depends(require_json_origin)])
    async def chat(body: ChatRequest, request: Request, auth=Depends(authenticate)):
        user, _ = auth
        uid, state = user["id"], request.app.state
        await asyncio.to_thread(limited, state.store, f"chat:{uid}", state.settings.requests_per_minute, 60)
        async with state.locks[int(uid[:8], 16) % 64]:
            if await asyncio.to_thread(pending_approval, state.workflow, uid):
                raise HTTPException(409, "Resolve the pending approval first.")
            if state.settings.mode == "live":
                if not model_configured():
                    raise HTTPException(503, "Live AI is not configured. Contact the administrator.")
                # Global quota limits paid traffic across newly created accounts, too.
                await asyncio.to_thread(limited, state.store, "live-chat-global", state.settings.live_daily_limit, 86400)
            started = time.perf_counter()
            try:
                question = body.question.strip()
                if not question or not await safety(state.settings, [{"role": "user", "content": question}]):
                    return {"answer": "Request blocked by safety policy.", "route": "guardrails", "mode": state.settings.mode}
                memory = await recall_memory(state.settings, state.store, uid, question)
                result = await asyncio.to_thread(state.workflow.invoke, fresh_state(question, body.compare, memory), thread_config(uid))
                pending = await asyncio.to_thread(pending_approval, state.workflow, uid)
                if pending:
                    return {**pending, "mode": state.settings.mode,
                            "decision_audit": {"route": "approval", "confidence": result.get("confidence", -1),
                                               "review_required": True, "source_count": 0}}
                return await complete(state.settings, state.store, uid, result, round((time.perf_counter()-started)*1000))
            except GeminiBlocked:
                return {"answer": "Request or response blocked by Gemini safety settings.", "route": "guardrails", "mode": state.settings.mode}
            except Exception as exc:
                logger.error("Chat failed (%s)", type(exc).__name__)
                status = getattr(exc, "status_code", None)
                detail = ("AI provider rejected its credentials. Contact the administrator." if status in (401, 403)
                          else "AI provider quota or rate limit reached. Try again later." if status == 429
                          else "AI or safety service temporarily unavailable. Your question can be retried.")
                raise HTTPException(502, detail) from None

    @api.post("/api/approve", dependencies=[Depends(require_json_origin)])
    async def approve(body: ApprovalRequest, request: Request, auth=Depends(authenticate)):
        user, _ = auth
        uid, state = user["id"], request.app.state
        await asyncio.to_thread(limited, state.store, f"approve:{uid}", state.settings.requests_per_minute, 60)
        async with state.locks[int(uid[:8], 16) % 64]:
            pending = await asyncio.to_thread(pending_approval, state.workflow, uid)
            if not pending or not hmac.compare_digest(pending["approval_id"], body.approval_id):
                raise HTTPException(409, "No matching pending approval.")
            started = time.perf_counter()
            try:
                result = await asyncio.to_thread(state.workflow.invoke, Command(resume=body.approved), thread_config(uid))
                return await complete(state.settings, state.store, uid, result, round((time.perf_counter()-started)*1000))
            except Exception as exc:
                logger.error("Approval failed (%s)", type(exc).__name__)
                raise HTTPException(502, "Approval workflow failed. Check server configuration.") from None

    return api


app = create_app()
