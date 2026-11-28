# AgentProbe dashboard (Next.js)

```bash
cp .env.example .env.local   # point NEXT_PUBLIC_API_URL at the backend
npm install
npm run dev                  # http://localhost:3000
npm run build && npm run lint
```

- `lib/api.ts`: typed API client (+ cold-start retry and the "waking up" banner)
- `app/`: pages (dashboard, agents, suites, runs, trace viewer, compare, leaderboard, safety, calibration, generate)
- `components/ui/`: shadcn/ui components; `components/`: app components
