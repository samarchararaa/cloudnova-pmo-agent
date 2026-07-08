# CloudNova PMO Agent

A Dockerized, domain-specific AI assistant for a **Project Management Office (PMO)**.
Application Area 8 — *Project Management Assistant*.

The agent answers grounded questions about an ongoing project, analyses team workload,
creates and completes tasks **under explicit human confirmation**, and generates
structured executive summaries — all inside Docker, runnable with a single command.

> **Design principle:** the LLM *reasons and routes*, while deterministic, validated,
> auditable tools perform every fact lookup and every state change. This keeps answers
> grounded and actions safe.

---

## Features

- **5 typed tools** — Information, Analysis, Action (create), Action (complete – bonus), Reporting
- **Deterministic intent router** in front of a bounded LangGraph ReAct agent
- **Confirmation gate** before every state-changing action (create / complete)
- **Three-layer memory** — short-term, explicit working memory, and long-term profile (bonus)
- **User-name capture & recall** across sessions (bonus)
- **Deterministic fallback** with a simulated human-handoff (no hallucinated answers)
- **Full trace logging** + a live agent-state sidebar (observability)
- **Dockerized** with a health check and one-command startup

---

## Architecture (7 layers)

| Layer | Technology |
|-------|-----------|
| Chat interface | Streamlit (+ live agent-state sidebar) |
| Orchestration | Deterministic intent router + LangGraph |
| LLM reasoning core | Ollama · Llama 3.1 (temperature 0) |
| Tool layer | 5 typed Python tools |
| Memory | MemorySaver + working memory + JSON profile |
| Data | SQLite (`cloudnova.db`) |
| Container | Docker + Docker Compose |

---

## Prerequisites

1. **Docker Desktop** (running)
2. **Ollama** with the Llama 3.1 model pulled on the host:
   ```bash
   ollama pull llama3.1
   ```
   Ollama must be running while you use the app (the container reaches it at
   `host.docker.internal:11434`).

---

## Run it (one command)

From the project folder:

```bash
docker compose up --build
```

Then open **http://localhost:8501**.

> First run downloads dependencies and builds the image (a few minutes).
> The database `cloudnova.db` ships seeded; to regenerate it, run `python database_setup.py`.

---

## Try these

| You type | What it shows |
|----------|---------------|
| `what is the current project status?` | Information tool (grounded) |
| `generate a project summary` | Reporting tool (completion % + risks) |
| `check the workload for Salil` | Analysis tool |
| `check the workload for John` | Handles unknown employee (no guessing) |
| `create a high priority task to configure the load balancer` | Confirmation gate → creates on Confirm |
| `mark the Configure Firewall task as complete` | Bonus completion tool |
| `my name is Samar` → restart → refresh | Long-term memory: "Welcome back, Samar" |
| `book me a flight to Paris` | Deterministic fallback + human handoff |

---

## Project structure

```
projectZSS1/
├── web_app.py          # Streamlit UI, intent router, memory, confirmation flow
├── agent_router.py     # Command-line version of the agent
├── agent_tools.py      # The 5 typed tools + logging + long-term profile
├── database_setup.py   # Creates & seeds the SQLite schema
├── cloudnova.db        # SQLite database (Employees, Tasks)
├── requirements.txt    # Python dependencies
├── Dockerfile          # Image build + health check
├── compose.yaml        # One-command service definition
├── .env.example        # Example environment file (no secrets)
├── .gitignore
└── README.md
```

---

## Safety & observability

- Every state change requires explicit **Confirm** (enforced in the UI *and* the tool).
- All inputs are validated (priority whitelist, non-empty description, task existence).
- Unsupported/misuse requests never reach the LLM — they hit the deterministic fallback.
- Every intent, tool call, result, confirmation, and fallback is written to
  `agent_trace.log` and shown live in the sidebar.

---

## Tech stack

LangGraph · Ollama (Llama 3.1) · Streamlit · SQLite · Docker

---

## Team

- **Salil Sleiman** — Tools Engineer
- **Zeinab Karout** — Agent Engineer
- **Samar Charara** — Platform & Interface

*Course project — Instructor: Dr. Mohamad Aoude, Faculty of Engineering.*

---

## Notes

- On a Windows bind mount the container runs as root so it can write the log/DB;
  a cloud deployment would use a named volume owned by a non-root user.
- AI development tools were used for debugging, containerisation, and documentation;
  all code was reviewed and understood by the team.
