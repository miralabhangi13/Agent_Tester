# Deploying AgentProbe for free

Everything below uses free plans that need **no credit card**: Neon (database), Render (API),
Vercel (dashboard) and GitHub (code + CI). If any page asks for a card, stop: you've picked a
paid plan by mistake.

```
Vercel (Next.js dashboard)  --HTTPS-->  Render (FastAPI API)  -->  Neon (Postgres)
                                              |
                                              +--> Groq / Gemini (LLM judge, free tiers)
```

Order matters: **GitHub → Neon → Render → Vercel → back to Render for CORS**. Each step needs a
value from the one before it.

---

## 0. Push the code to GitHub

1. Create an **empty public** repository on github.com, for example `agentprobe`. Don't add a
   README; the project already has one. Public repos get free GitHub Actions minutes.
2. In the project folder:
   ```bash
   git remote add origin https://github.com/<your-username>/agentprobe.git
   git push -u origin main
   ```
3. Before pushing, check that private files are not tracked:
   `git ls-files | grep -E "CLAUDE.md|PROGRESS.md|\.env$"` must print nothing.
4. Open the **Actions** tab: the `CI` and `AgentProbe quality gate` workflows should go green.

## 1. Neon: the database

1. neon.tech → **New project** → name `agentprobe`, pick the region closest to your Render
   region (for example *AWS Singapore* or *Frankfurt*), Postgres 16+.
2. **Dashboard → Connect** → copy the connection string. It looks like
   `postgresql://neondb_owner:****@ep-xxxx.aws.neon.tech/neondb?sslmode=require&channel_binding=require`
3. Keep it secret. You'll paste it into Render in the next step. You don't need to change the
   prefix; the app converts `postgresql://` to its async driver automatically.

The free plan gives 0.5–1 GB of storage and scales to zero when idle, which is plenty here.

## 2. Render: the API

1. render.com → **New + → Blueprint** → connect GitHub → pick the `agentprobe` repo.
   Render reads [`render.yaml`](../render.yaml) and proposes one **free** web service called
   `agentprobe-api`.
2. It asks for the values marked `sync: false`. Fill them in:

   | Key | Value |
   |---|---|
   | `DATABASE_URL` | the Neon connection string from step 1 |
   | `CORS_ORIGINS` | `http://localhost:3000` for now (you'll change it in step 4) |
   | `JUDGE_MODEL` | `openai/gpt-oss-120b` (or any model from Groq's current free list) |
   | `AGENT_MODEL` | `openai/gpt-oss-20b` |
   | `GROQ_API_KEY` | your key from console.groq.com |
   | `GEMINI_MODEL` | `gemini-flash-lite-latest` |
   | `GEMINI_API_KEY` | your key from aistudio.google.com |

3. **Apply**. The first deploy installs the dependencies, runs `alembic upgrade head` (creates the
   tables in Neon), then starts uvicorn. Because the database is empty, it **seeds itself**: the
   3 demo agents, the 3 example suites and 9 finished runs (`SEED_DEMO_ON_STARTUP=true`).
4. Copy your service URL, e.g. `https://agentprobe-api.onrender.com`, and check:
   - `https://agentprobe-api.onrender.com/health` → `{"status":"ok",...}`
   - `https://agentprobe-api.onrender.com/docs` → the interactive API docs
   - `https://agentprobe-api.onrender.com/api/runs` → 9 runs (give them ~30 s after the first start)

Free plan notes: the service **sleeps after 15 minutes** without traffic and takes about a minute
to wake up. The dashboard shows a "Waking up the server" banner meanwhile. A run that was going
on when it slept is marked `interrupted`; open it and click **Resume**. The disk is wiped on every
restart, which is why everything lives in Neon.

## 3. Vercel: the dashboard

1. vercel.com → **Add New… → Project** → import the `agentprobe` GitHub repo.
2. **Root Directory: `frontend`** (important). Framework preset: Next.js (auto-detected).
3. **Environment Variables**: `NEXT_PUBLIC_API_URL` = your Render URL from step 2 (no trailing
   slash). It is baked in at build time, so if you change it later, redeploy.
4. **Deploy**. You get a URL like `https://agentprobe-<something>.vercel.app`.

## 4. Allow the dashboard to call the API (CORS)

1. Render → `agentprobe-api` → **Environment** → set `CORS_ORIGINS` to your Vercel URL, e.g.
   `https://agentprobe-xyz.vercel.app` (exact, no trailing slash). To allow more than one,
   separate them with commas, e.g. `https://agentprobe-xyz.vercel.app,http://localhost:3000`.
2. **Save** → Render redeploys (~2 min).
3. Open the Vercel URL. You should see the dashboard with the seeded runs.

## 5. Optional: CI against your live agent

- GitHub repo → **Settings → Secrets and variables → Actions**:
  - Variable `AGENT_URL` = the URL of an agent you want to test on every push
    (for example `https://agentprobe-api.onrender.com/demo-agents/good-agent`).
  - Secret `GROQ_API_KEY` + variable `JUDGE_MODEL`, if you want the LLM judge in CI as well.

## Troubleshooting

| Symptom | Fix |
|---|---|
| Dashboard says "Cannot reach the API" | Check `NEXT_PUBLIC_API_URL` on Vercel, then redeploy Vercel. |
| Browser console shows a CORS error | `CORS_ORIGINS` on Render must match the Vercel URL exactly. |
| Render deploy fails at `alembic upgrade head` | `DATABASE_URL` is wrong, or the Neon project is paused; open Neon once to wake it. |
| Judge checks show "skipped" | `GROQ_API_KEY` or `JUDGE_MODEL` is missing on Render. |
| Judge checks fail with HTTP 429 | Free-tier rate limit. The client falls back to Gemini and retries; lower `LLM_RPM` if it keeps happening. |
| Want to re-seed | Delete all agents in the dashboard, then restart the Render service (or call `POST /api/demo/seed?with_runs=true`). |

## Running against Neon from your own computer (optional)

Locally the app uses SQLite. To run migrations against Neon from Windows:

```bash
cd backend
set DATABASE_URL=postgresql://...      # PowerShell: $env:DATABASE_URL="postgresql://..."
alembic upgrade head
```

(`alembic/env.py` switches Windows to the selector event loop that psycopg's async mode needs.)
