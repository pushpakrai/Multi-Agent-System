# ✈️ TripDesk AI — Multi-Agent Travel Support

An authenticated travel support application with LangGraph orchestration, source-aware research, sample policy retrieval, durable approval workflows, and a browser-based chat interface.

**Python 3.12 · FastAPI · LangGraph · Google Gemini · SQLite / PostgreSQL · JWT · Docker**

> TripDesk is a demonstration application. Approval never changes a real reservation or makes a payment. Use fictional travel information.

**[Open the deployed demo](https://tripdesk-ai-pushpak.onrender.com/)** — select **Explore offline preview** to explore all four routes without registration. The free instance may take a minute to start.

## ✨ Features

| Capability | Implementation |
| --- | --- |
| 🎟️ Guest preview | No account, no retained conversation or paid API calls; isolated deterministic graph and simulated approvals |
| ✨ Dual mode | Gemini-powered answers and structured routing when configured; independent offline preview |
| 🤖 Agent routing | Four paths for support, booking guidance, research, and approval |
| 🔐 Authentication | Password hashing with scrypt, signed JWT cookies, expiration and server-side revocation |
| 💾 Persistence | SQLite accounts, session records and chat history. LangGraph checkpoints use SQLite by default or configured PostgreSQL |
| 👤 Human approval | Pending decisions survive restarts; approval identifiers are bound to the authenticated account |
| 📚 Policy retrieval | BM25 over fictional sample guidance; optional OpenAI embeddings and Reciprocal Rank Fusion |
| 🔎 Live research | Ateve web evidence, numbered citation checks and optional Highlights/full-text token comparison |
| 🧠 Memory | Local conversation history and optional Pinecone semantic recall in live mode |
| 🛡️ Safety | Gemini generation safety settings and local payment-number filtering; OpenAI moderation / optional NeMo for legacy OpenAI mode, origin and JSON checks for mutations, per-account request limits |
| 🧪 Quality checks | Offline integration tests, a 20-prompt routing evaluation and GitHub Actions |
| 🐳 Deployment | Dockerfile and Docker Compose for a single-worker local deployment |

### 🧭 Try the four routes

| Sample prompt | Expected route |
| --- | --- |
| What should I pack for a weekend at the beach? | Support |
| How do I change a flight date myself? | Booking |
| What are the current baggage rules for Air India? | Research |
| Change my flight to next Friday. | Approval |

## 🚀 Start in offline demo mode

Without a Gemini or OpenAI key, automatic mode uses deterministic routing rules and sample responses. Set TRIPDESK_MODE=demo to force this mode. No external model, search, or vector database credentials are required. It exercises the same graph structure and real checkpointing used by live mode. The demo safety filter is intentionally limited and is not a substitute for NeMo Guardrails.

Clone and install with Python 3.12.

```bash
git clone https://github.com/pushpakrai/Multi-Agent-System.git
cd Multi-Agent-System
python -m venv .venv
```

Activate the environment with `source .venv/bin/activate` on macOS/Linux or `.\.venv\Scripts\Activate.ps1` in Windows PowerShell.

```bash
python -m pip install -r requirements-core.txt
python -m uvicorn app.main:app --reload
```

Open [TripDesk](http://127.0.0.1:8000). Try the guest preview for cost-free, stateless exploration of all four demo routes. Guest input is limited to 1,000 characters and rate limited, and guest decisions are simulations rerun against the original question (not persisted approval tokens). Create an account with a username or email-style identifier and a unique password of at least 12 characters. Email identifiers are not verified and do not provide Google sign-in or password recovery. Ask one of the sample questions. If a request pauses for approval, refresh the page or restart the server and sign in again to resume it.

The [interactive API documentation](http://127.0.0.1:8000/docs) is available locally. By default, the service binds to loopback.

## ⚙️ Configure live AI mode

Gemini is the preferred generation provider. The default Docker image and core dependencies support Gemini's REST API without another SDK.

```bash
# Set locally in .env, or configure as private environment variables on Render.
TRIPDESK_MODE=auto
TRIPDESK_PROVIDER=gemini
GEMINI_API_KEY=your_private_key
GEMINI_MODEL=gemini-3.5-flash-lite
```

Restart the app. Create an account to use live AI with structured route selection and generated answers; choose **Explore offline preview** for the independent, no-key graph. The live status indicates configuration, not a successful API request. The application never silently replaces a failed live model response with sample text.

Google offers free-tier text generation for eligible projects and models. Check [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing) and your project tier; quotas and availability can change. Do not enable billing if you intend to remain on the free tier. Google Search grounding is not enabled by this application. Current-information research requires separately configured Ateve access; otherwise the app explicitly states that current facts could not be verified.

Use fictional details: free-tier model requests may be used by Google to improve its products. Gemini mode uses provider generation safety settings and local payment-number filtering, not a separate OpenAI moderation service. The legacy OpenAI path remains available by setting `TRIPDESK_PROVIDER=openai` and `OPENAI_API_KEY`; full dependencies are required for optional NeMo and Pinecone integrations.

### 🌐 Deploy on Render

Configure only server-side environment variables:

- `TRIPDESK_MODE=auto`, `TRIPDESK_PROVIDER=gemini`, `GEMINI_API_KEY`, and optionally `GEMINI_MODEL`.
- `TRIPDESK_PUBLIC_ORIGIN` (exact HTTPS service URL), `TRIPDESK_SECURE_COOKIES=true`, and a strong `TRIPDESK_JWT_SECRET`.
- `TRIPDESK_LIVE_DAILY_LIMIT=30` (global chat-request quota, **not** a hard dollar cap; free-instance restarts reset the local counter).

Keys must never be embedded in Git, frontend JavaScript, screenshots or logs. Rotate exposed keys in Google AI Studio. `GET /health` reports configured capabilities without revealing secrets or verifying provider credentials. Render free instances can sleep and reset local accounts, history, checkpoints and rate limits. For durable storage, use a persistent volume and a single application worker.

In legacy OpenAI mode, an existing Pinecone index must be dense, cosine and 1,536-dimensional. The app attempts to initialize it when semantic memory is used. If semantic memory is unavailable, local account history remains available. Live safety checks fail closed on service errors.

Sample policy documents live in [app/data/sample_policies.json](app/data/sample_policies.json). They are fictional guidance, never current airline rules. In legacy OpenAI mode, set `TRIPDESK_SEMANTIC_POLICY_SEARCH=true` to add OpenAI embedding similarity to BM25 results using Reciprocal Rank Fusion. If the embedding service fails, retrieval falls back to BM25.

Live research uses Ateve. Compare mode makes an additional answer-generation call only when the returned sources include both Highlights and full text. The UI shows answer-generation token usage when provided. Citation checks verify numbered references against returned URLs; they do not prove each claim is supported.

## 🏗️ Research and approvals

```mermaid
flowchart TD
    A[Authenticated chat] --> G{Input safety}
    G -->|Allowed| S[Supervisor]
    G -->|Blocked| B[Blocked response]
    S --> U[Support]
    S --> K[Booking guidance]
    S --> R[Web research]
    S --> H[Approval interrupt]
    U --> V[Response]
    K --> V
    R --> V
    V --> C[Output safety and citation checks]
    H --> D{User decision}
    D --> F[Fixed simulation result]
    C --> J[Account history]
    F --> J
```

Graph state is checkpointed with a thread identifier derived from the account. A pending decision is read directly from the persisted graph. A second account cannot resume that decision. Completed approval identifiers cannot be reused.

`POST /api/preview` accepts `{"question": "Cancel my hotel reservation."}`; submit the same question with `"approved": false` or `true` to demonstrate the decision. It always runs the demo graph even when live AI is configured.

The public API returns the answer, route, source metadata, retrieval mode and available usage. Raw search excerpts and private recalled memory remain server-side.

### 🗃️ Optional PostgreSQL checkpoints

For local development, SQLite works without another service. To use PostgreSQL for LangGraph checkpoints, supply a DSN in `TRIPDESK_CHECKPOINT_DSN` for a database you control. The application initializes the LangGraph checkpoint tables on startup. Accounts, sign-in sessions, rate limits and local history still use SQLite.

Changing the checkpoint backend does not migrate previous conversations or approvals. Keep the chosen backend and local data directory stable across restarts.

## 🔌 API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/health` | Local service status and mode |
| POST | `/api/register` | Create an account if registration is enabled |
| POST | `/api/login` | Sign in |
| POST | `/api/logout` | Revoke the current session |
| GET | `/api/session` | Account, recent history and pending approval |
| POST | `/api/chat` | Submit a question |
| POST | `/api/approve` | Resume a pending simulated decision |

JSON requests must preserve the account cookie. Authentication failure returns 401, an unresolved or invalid approval returns 409, the rate limiter returns 429, and unavailable live dependencies can return 502. Do not put real travel records or passwords in chat questions.

## 🧪 Tests and evaluation

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
python evaluate_routes.py --demo
```

The tests exercise real LangGraph execution and SQLite persistence, JWT validation/revocation, account isolation, approval replay protection, rate limits, policy retrieval and citation-reference checks. The PostgreSQL integration test runs when `TRIPDESK_TEST_POSTGRES_DSN` is set to a disposable test database.

The evaluator contains 20 labelled single-turn prompts. Preview them with `python evaluate_routes.py`. Run `--demo` for the deterministic rules or `--run` with a configured Gemini or OpenAI key for the live supervisor. The latter makes provider calls and measures routing only.

```bash
python evaluate_routes.py --run > routing-report.json
```

Results include correctly routed requests, misroutes, provider errors and approval misroutes. Demo results do not measure live model accuracy.

## 🐳 Docker

Copy `.env.example` to `.env`, then run:

```bash
docker compose up --build
```

The default image includes the lightweight Gemini REST integration and legacy OpenAI client. To use optional NeMo or Pinecone, build with `INSTALL_LIVE=true` and set the relevant configuration. The Compose volume retains local account data and checkpoints. An external PostgreSQL DSN must be reachable from the container.

## 🔐 Deployment considerations

- For a local demo, the service generates a signing key inside the ignored data directory. For HTTPS deployment, set a strong `TRIPDESK_JWT_SECRET` and enable `TRIPDESK_SECURE_COOKIES`.
- When behind an HTTPS-terminating proxy, set `TRIPDESK_PUBLIC_ORIGIN` to the exact public origin (for example, `https://your-service.onrender.com`) so cookie-authenticated POST requests validate correctly.
- Run one API worker. Per-account workflow locks are currently in process memory. Multi-worker operation requires a distributed lock or database-based workflow claim mechanism.
- Review public registration, ingress limits, proxy configuration, privacy and data-retention requirements before exposing the service. Keep database files and model credentials private.
- LangSmith tracing is optional and may transmit workflow data to an external service. Enable it only for suitable test traffic.
- Checkpoints and saved history contain chat text. Use synthetic data. The current app does not implement account deletion or automatic history expiry.
- A process interruption after a graph completes but before its history write can leave the latest answer absent from the history list.
- NeMo checks, model evaluations and citation validation cannot guarantee factual accuracy or safety.

## 📄 Source and license

Based on the [Apache-2.0 licensed Travel Support Agent project](https://github.com/entbappy/Travel-Tourism-Customer-Support-Multi-Agent-System). This edition adds authentication, persistent state, offline execution, sample-policy retrieval, tests and container/CI configuration.

See [LICENSE](LICENSE).

## Decision audit and review

Responses include a compact decision audit with the selected route, source count and, when available, the live supervisor's self-reported confidence. The audit is saved with completed conversation history and displayed in the chat. It excludes raw prompts and model reasoning from the audit object.

Live routing below 0.65 confidence pauses and asks the user to clarify or consult the provider. No human reviewer is connected. This threshold is a heuristic and model confidence is not calibrated. Approval remains a simulation and never changes a booking. Offline routing does not produce confidence scores. Pending reviews can be rejected safely.

Security testing should include indirect prompt injection and malicious retrieved content. See the [OWASP guidance](https://cheatsheetseries.owasp.org/cheatsheets/LLM_Prompt_Injection_Prevention_Cheat_Sheet.html). These controls do not guarantee resistance to injection.

Research evidence is size-limited and malformed search-result fields are handled defensively. This reduces oversized or malformed provider output but does not prevent prompt injection. Live provider behavior and prompt-injection resistance require separate evaluation.
