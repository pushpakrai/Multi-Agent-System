# Travel Support AI — Implementation Order

Follow this file-by-file sequence to build the project.

| Step | File | Responsibility |
|---|---|---|
| 1 | `app/__init__.py` | Initialize the Python package. |
| 2 | `requirements.txt` | Define project dependencies. |
| 3 | `.env.example` | Define required API keys and settings. |
| 4 | `.gitignore` | Exclude secrets and temporary files. |
| 5 | `.env` | Configure OpenAI, Ateve and Pinecone API keys. |
| 6 | `app/config.py` | Load environment variables and initialize the LLM. |
| 7 | `app/services/ateve.py` | Integrate Ateve Web Search, Highlights and source extraction. |
| 8 | `app/services/memory.py` | Automatically initialize Pinecone and store/retrieve conversation memory. |
| 9 | `guardrails/config.yml` | Configure NeMo input and output safety checks. |
| 10 | `guardrails/prompts.yml` | Define AI safety policies and restrictions. |
| 11 | `app/services/safety.py` | Implement message safety validation. |
| 12 | `app/agents.py` | Implement Supervisor, Research, Booking, Support, Response and Approval nodes. |
| 13 | `app/graph.py` | Connect agents using LangGraph, conditional routing and human approval. |
| 14 | `app/main.py` | Build FastAPI endpoints, session management and workflow execution. |
| 15 | `app/templates/index.html` | Create the chat interface and agent activity panels. |
| 16 | `app/static/style.css` | Style the responsive, scrollable chat interface. |
| 17 | `app/static/app.js` | Connect frontend to backend and handle chat and approval interactions. |
| 18 | `tests/test_ateve.py` | Test Ateve search requests and evidence formatting. |
| 19 | `README.md` | Document setup and application usage. |

Run: `uvicorn app.main:app --reload`
