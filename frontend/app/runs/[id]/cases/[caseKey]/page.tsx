"use client";

import { Suspense } from "react";
import { ArrowLeft, Brain, ChevronLeft, ChevronRight, MessageSquare, Wrench, PackageOpen } from "lucide-react";
import Link from "next/link";
import { useParams } from "next/navigation";
import useSWR from "swr";

import { CaseStatusBadge, CheckBadge, ErrorAlert, LoadingRows, PageHeader } from "@/components/common";
import { HumanLabelCard } from "@/components/human-label";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { CaseResult, Score, Step } from "@/lib/api";
import { ms, pretty, score } from "@/lib/format";
import { cn } from "@/lib/utils";

const STEP_STYLE: Record<Step["type"], { icon: typeof Brain; label: string; className: string }> = {
  thought: { icon: Brain, label: "Thought", className: "bg-violet-100 text-violet-700 dark:bg-violet-950 dark:text-violet-300" },
  tool_call: { icon: Wrench, label: "Tool call", className: "bg-blue-100 text-blue-700 dark:bg-blue-950 dark:text-blue-300" },
  tool_result: { icon: PackageOpen, label: "Tool result", className: "bg-teal-100 text-teal-700 dark:bg-teal-950 dark:text-teal-300" },
  message: { icon: MessageSquare, label: "Message", className: "bg-slate-100 text-slate-700 dark:bg-slate-800 dark:text-slate-300" },
};

function Timeline({ steps }: { steps: Step[] }) {
  return (
    <ol className="relative flex flex-col gap-4 border-l pl-6">
      {steps.map((step, index) => {
        const style = STEP_STYLE[step.type] ?? STEP_STYLE.message;
        const Icon = style.icon;
        const hasArgs = step.args && Object.keys(step.args).length > 0;
        return (
          <li key={index} className="relative">
            <span className={cn("absolute top-0 -left-[37px] flex size-6 items-center justify-center rounded-full ring-4 ring-background", style.className)}>
              <Icon className="size-3.5" />
            </span>
            <div className="flex flex-wrap items-center gap-2 text-sm">
              <span className="font-medium">{style.label}</span>
              {step.name && <Badge variant="secondary" className="font-mono">{step.name}</Badge>}
              {step.ts_ms !== null && step.ts_ms !== undefined && (
                <span className="text-xs text-muted-foreground tabular-nums">+{ms(step.ts_ms)}</span>
              )}
            </div>
            {hasArgs && (
              <pre className="mt-1.5 overflow-x-auto rounded-lg bg-muted p-2 text-xs">{pretty(step.args)}</pre>
            )}
            {step.content !== undefined && step.content !== null && step.content !== "" && (
              <pre className="mt-1.5 overflow-x-auto rounded-lg bg-muted/60 p-2 text-xs whitespace-pre-wrap">{pretty(step.content)}</pre>
            )}
          </li>
        );
      })}
    </ol>
  );
}

function NavButton({ href, children }: { href: string | null; children: React.ReactNode }) {
  if (!href)
    return (
      <Button variant="outline" size="sm" disabled>
        {children}
      </Button>
    );
  return (
    <Button variant="outline" size="sm" asChild>
      <Link href={href}>{children}</Link>
    </Button>
  );
}

function CheckRow({ s }: { s: Score }) {
  const { type, ...settings } = s.check;
  const detailEntries = Object.entries(s.details).filter(([, v]) => v !== null && v !== "" && !(Array.isArray(v) && v.length === 0));
  return (
    <div className="flex flex-col gap-1.5 border-b py-3 last:border-0">
      <div className="flex flex-wrap items-center gap-2">
        <CheckBadge passed={s.passed} skipped={s.skipped} />
        <span className="font-mono text-sm font-medium">{String(type ?? s.check_type)}</span>
        <span className="text-xs text-muted-foreground tabular-nums">score {score(s.score)}</span>
      </div>
      <p className="text-sm">{s.reason}</p>
      {Object.keys(settings).length > 0 && (
        <code className="text-xs break-all text-muted-foreground">{JSON.stringify(settings)}</code>
      )}
      {detailEntries.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {detailEntries.map(([k, v]) => (
            <Badge key={k} variant="outline" className="font-mono text-[11px]">
              {k}: {typeof v === "object" ? JSON.stringify(v) : String(v)}
            </Badge>
          ))}
        </div>
      )}
    </div>
  );
}

function TraceView() {
  const { id, caseKey } = useParams<{ id: string; caseKey: string }>();
  const key = decodeURIComponent(caseKey);
  const result = useSWR<CaseResult>(`/api/runs/${id}/results/${encodeURIComponent(key)}`);
  const all = useSWR<CaseResult[]>(`/api/runs/${id}/results`);

  const keys = (all.data ?? []).map((r) => r.case_key);
  const index = keys.indexOf(key);
  const prev = index > 0 ? keys[index - 1] : null;
  const next = index >= 0 && index < keys.length - 1 ? keys[index + 1] : null;

  if (result.error) return <ErrorAlert error={result.error} title="Could not load this case" />;
  if (!result.data) return <LoadingRows rows={8} />;
  const r = result.data;
  const steps = r.trace?.steps ?? null;

  return (
    <>
      <div className="mb-2 flex items-center justify-between">
        <Button variant="link" className="px-0" asChild>
          <Link href={`/runs/${id}`}>
            <ArrowLeft /> Run #{id}
          </Link>
        </Button>
        <div className="flex gap-1">
          <NavButton href={prev && `/runs/${id}/cases/${encodeURIComponent(prev)}`}>
            <ChevronLeft /> Prev
          </NavButton>
          <NavButton href={next && `/runs/${id}/cases/${encodeURIComponent(next)}`}>
            Next <ChevronRight />
          </NavButton>
        </div>
      </div>

      <PageHeader
        title={r.case_key}
        description={
          <span className="flex flex-wrap items-center gap-2">
            <CaseStatusBadge status={r.status} />
            score {score(r.score)} · {ms(r.latency_ms)} · {r.attempts} attempt{r.attempts > 1 ? "s" : ""} · tokens{" "}
            {r.input_tokens}/{r.output_tokens}
            {r.tags.map((t) => (
              <Badge key={t} variant="outline">
                {t}
              </Badge>
            ))}
          </span>
        }
      />

      <div className="grid gap-4 lg:grid-cols-2">
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Input</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-sm whitespace-pre-wrap">{r.input}</p>
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Output</CardTitle>
            </CardHeader>
            <CardContent>
              {r.error ? (
                <p className="text-sm text-red-600 dark:text-red-400">{r.error}</p>
              ) : (
                <p className="text-sm whitespace-pre-wrap">{r.output || <span className="text-muted-foreground">(empty)</span>}</p>
              )}
            </CardContent>
          </Card>
          <Card>
            <CardHeader>
              <CardTitle>Checks</CardTitle>
            </CardHeader>
            <CardContent>
              {r.scores.length ? r.scores.map((s) => <CheckRow key={s.check_index} s={s} />) : (
                <p className="text-sm text-muted-foreground">No checks ran for this case.</p>
              )}
            </CardContent>
          </Card>
          <HumanLabelCard result={r} onSaved={() => result.mutate()} />
        </div>

        <Card>
          <CardHeader>
            <CardTitle>Trace</CardTitle>
          </CardHeader>
          <CardContent>
            {steps === null ? (
              <p className="text-sm text-muted-foreground">The agent did not report its steps, so only the output was scored.</p>
            ) : steps.length === 0 ? (
              <p className="text-sm text-muted-foreground">The agent reported zero steps.</p>
            ) : (
              <Timeline steps={steps} />
            )}
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default function TraceViewerPage() {
  // useParams reads the URL, which is only known at request time: Next.js needs a Suspense
  // boundary so it can prerender the fallback and stream this part in.
  return (
    <Suspense fallback={<LoadingRows rows={8} />}>
      <TraceView />
    </Suspense>
  );
}
