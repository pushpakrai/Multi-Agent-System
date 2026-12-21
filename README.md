# ✈️ TripDesk AI — Multi-Agent Travel Support

Ask **“How do I cancel my hotel reservation?”** and the assistant explains the steps. Say **“Cancel my hotel reservation”** and the chat pauses for approval. A LangGraph supervisor decides which path to take.

TripDesk AI is a Python and FastAPI demo for travel questions, booking guidance and web research. The browser interface, titled **Travel Support AI**, shows the selected route and the evidence behind research answers.

> **Demo only.** Approving a request returns a confirmation. No airline, hotel or payment system is connected. Use fictional travel details.

## 🧭 Try the four routes

| Example question | Expected route | What to look for |
| --- | --- | --- |
| What should I pack for a weekend at the beach? | `support` | General advice without a web search |
| How do I change a flight date myself? | `booking` | Instructions for changing a reservation |
| What are the current cabin baggage rules for Air India? | `research` | A search query and numbered sources, or a warning if no results come back |
| Change my flight to next Friday. | `approval` | **Approve** and **Reject** buttons that resume the paused workflow |

Try the two flight-change prompts in separate turns. The **Agent activity** panel shows why the supervisor chose the booking route. The approval route asks you to decide before sending another message.

## 🚀 Run locally

Use Python 3.12 and credentials for OpenAI, [Ateve](https://ateve.ai/) and Pinecone. If you already have the code, open the repository root and skip the first two commands.

```bash
git clone https://github.com/pushpakrai/Multi-Agent-System.git
cd Multi-Agent-System
python -m venv .venv
```

Activate the virtual environment using the command for your shell.

| Shell | Command |
| --- | --- |
| Windows PowerShell | `.\.venv\Scripts\Activate.ps1` |
| macOS or Linux with Bash or Zsh | `source .venv/bin/activate` |

```bash
python -m pip install -r requirements.txt
```

Create a local `.env` file beside [requirements.txt](requirements.txt). Fill in the first three values. The remaining lines show the defaults.

```dotenv
OPENAI_API_KEY=
ATEVE_API_KEY=
PINECONE_API_KEY=

OPENAI_MODEL=gpt-4o-mini
ATEVE_BASE_URL=https://api.ateve.ai
PINECONE_INDEX_NAME=travel-support-memory
PINECONE_CLOUD=aws
PINECONE_REGION=us-east-1
```

Keep credentials out of Git. API calls and index storage may incur charges. At startup the app creates the Pinecone index if it is missing. An existing index must use **dense vectors, 1,536 dimensions and cosine similarity**. NVIDIA NeMo Guardrails uses the model specified separately in [guardrails/config.yml](guardrails/config.yml).

```bash
python -m uvicorn app.main:app --reload
```

Open the [chat interface](http://127.0.0.1:8000/) or [interactive API docs](http://127.0.0.1:8000/docs). Start with the chat page to establish a session.

## 🔎 Inspect a research answer

Ask the baggage question above with **Compare full text vs Highlights** enabled. In **Agent activity**, inspect the search query, source links and publication dates. Expand **Raw Ateve results** and **Evidence sent to LLM** to see how the source text was selected.

The search client requests up to five results and up to 5,000 characters of text per result. With results available, comparison mode makes an extra model call using the longer text. The UI compares the input tokens reported for the two answers. Check that both Highlights and text are present before interpreting the numbers. This comparison covers answer generation only.

The model is prompted to cite sources. Verify important travel details with the relevant airline, airport or government agency.

## ⚙️ How the workflow runs

1. [FastAPI](app/main.py) reads the `travel_session` cookie and checks the question through [NeMo Guardrails](guardrails/prompts.yml).
2. [Pinecone memory](app/services/memory.py) uses OpenAI `text-embedding-3-small` embeddings to recall up to four relevant turns from the session.
3. The [supervisor](app/agents.py) uses LangChain and structured OpenAI output to select a route. Support and booking supply instructions to the shared response node. Research adds [Ateve evidence](app/services/ateve.py).
4. The [LangGraph workflow](app/graph.py) checks generated answers before returning them. For human-in-the-loop approval, a LangGraph interrupt pauses execution until the user decides. The workflow then returns a fixed message.
5. The app attempts to save the completed turn in Pinecone. The UI reports whether the write succeeded.

**Session limits.** The server keeps sessions, pending approvals and graph checkpoints in process memory. Restarting it loses that state. Conversation text and embeddings stored in Pinecone can persist after a restart. Use one local server process and avoid personal or payment data.

## 🔌 Try the API

| Request | Purpose |
| --- | --- |
| `GET /` | Start or resume a browser session |
| `POST /api/chat` | Send a question of 1–4,000 characters and an optional `compare` flag |
| `POST /api/approve` | Resume a pending request with its `approval_id` and an `approved` boolean |

With the server running, this Python example keeps the same cookie across requests and rejects the simulated change if the supervisor requests approval.

```python
import requests

base = "http://127.0.0.1:8000"
with requests.Session() as session:
    session.get(base + "/", timeout=10).raise_for_status()
    response = session.post(
        base + "/api/chat",
        json={"question": "Cancel my hotel reservation.", "compare": False},
        timeout=180,
    )
    response.raise_for_status()
    reply = response.json()
    print(reply["route"], reply.get("answer") or reply.get("approval"))

    if "approval_id" in reply:
        decision = session.post(
            base + "/api/approve",
            json={"approval_id": reply["approval_id"], "approved": False},
            timeout=90,
        )
        decision.raise_for_status()
        print(decision.json()["answer"])
```

If the API returns **401**, open `/` again and reuse its session cookie. A **409** means a decision is still pending or the approval ID does not match the session. For **502**, check the server logs for the failed service.

## 🧪 Evaluate the supervisor

To use the optional routing check, place `evaluate_routes.py` beside `requirements.txt`. It contains 20 synthetic prompts, five per route, including paired requests for advice and action.

```bash
python evaluate_routes.py
```

The default command previews the cases offline. To evaluate the configured OpenAI model, run the command below. It makes one supervisor invocation per prompt and may incur API charges.

```bash
python evaluate_routes.py --run > routing-report.json
```

Review `approval_misroutes` first. It counts requests for an action that the supervisor sent to a different route. The JSON report lists each expected and actual route. Failed calls count against the overall score and appear separately under `errors`.

This check uses empty conversation history and calls the supervisor directly. Answer quality, web search, guardrails and approval execution need separate tests.

## 📄 Source and license

The original application is distributed under the [Apache License 2.0](LICENSE). This edition updates the setup instructions and examples and documents an optional routing evaluation.
