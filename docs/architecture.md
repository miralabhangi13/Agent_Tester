# Architecture

## Big picture

```mermaid
flowchart LR
    subgraph Browser
      UI["Next.js dashboard<br/>(Vercel)"]
    end
    subgraph CI["GitHub Actions"]
      CLI["agentprobe CLI"]
    end
    subgraph API["FastAPI service (Render)"]
      R["REST routes<br/>/api/*"]
      M["RunManager<br/>(asyncio tasks)"]
      RN["Runner<br/>semaphore + RPM limiter<br/>+ retries + timeouts"]
      AD["Adapters<br/>HTTP / Python / demo"]
      SC["Scorers<br/>rules, trajectory,<br/>safety, LLM judge"]
      LLM["LLMClient<br/>groq → gemini → ollama"]
      DA["Demo agents<br/>/demo-agents/*"]
    end
    DB[("Postgres (Neon)<br/>SQLite locally")]
    AG["Your agent<br/>(any HTTP service)"]
    G["Groq / Gemini<br/>free tiers"]

    UI -- "REST + polling" --> R
    R --> M --> RN
    CLI --> RN
    RN --> AD --> AG
    AD --> DA
    RN --> SC --> LLM --> G
    M -- "save after every case" --> DB
    R --> DB
    SC -- "judge cache" --> DB
```

## One run, step by step

```mermaid
sequenceDiagram
    participant U as Dashboard
    participant A as API
    participant M as RunManager
    participant R as Runner
    participant G as Agent
    participant J as LLM judge
    participant D as Database

    U->>A: POST /api/runs {agent, suite}
    A->>D: insert run (status=queued, suite snapshot)
    A->>M: start(run_id)
    A-->>U: 202 Accepted
    loop every case (max N at once)
        M->>R: run_case
        R->>G: POST {input, context}
        G-->>R: {output, steps, usage}
        R->>J: rubric + answer (only on a cache miss)
        J-->>R: {score, reason}
        R-->>M: CaseResult
        M->>D: save result + scores (own transaction)
    end
    M->>D: status=completed, totals
    U->>A: GET /api/runs/{id} (polling every 1.5 s)
```

## Folders

| Folder | What lives there |
|---|---|
| `backend/app/core` | Pydantic models, YAML loader, settings, rate limiter, compare + stats |
| `backend/app/adapters` | how to call an agent: HTTP, Python function, built-in demo |
| `backend/app/runner` | `runner.py` (one suite run, in memory) + `manager.py` (background runs + DB) |
| `backend/app/scorers` | rule scorers, trajectory, safety, LLM judge, registry |
| `backend/app/llm` | provider (OpenAI-compatible), client with fallback, judge cache |
| `backend/app/db` | SQLAlchemy tables, sessions, DB judge cache; `alembic/` holds migrations |
| `backend/app/api` | REST routes + response schemas |
| `backend/app/demo_agents` | 3 demo agents + their fake tools |
| `backend/app/cli` | `agentprobe run / validate / compare` |
| `frontend/` | Next.js dashboard (`lib/api.ts` is the typed client) |
| `suites/` | example suites: basics, tools, safety |

## Key design decisions

- **One validator everywhere.** The CLI, the API and the YAML editor all use `parse_suite`, so a
  suite is valid or invalid in the same way everywhere.
- **Adapters call once; the runner owns policy.** Retries, timeouts and latency measurement are
  written once in the runner, so every adapter gets them for free.
- **Never crash a run.** Agent errors become `error` results, scorer bugs become failed scores,
  and the judge marks its own outages, so one bad case never stops the other 99.
- **Free tiers shape the design.** No background-worker service exists on Render's free plan, so
  runs are asyncio tasks saved after every case. LLM calls are rate-limited, fall back between
  providers on 429/5xx, and are cached by a content hash.
- **Snapshots, not references.** A run stores a copy of its suite, so editing a suite never
  rewrites history.
