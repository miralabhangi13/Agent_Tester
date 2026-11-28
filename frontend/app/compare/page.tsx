"use client";

import { GitCompareArrows } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";
import useSWR from "swr";

import { CaseStatusBadge, EmptyState, ErrorAlert, LoadingRows, PageHeader, StatCard } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { query, type CaseChange, type CaseStatus, type Comparison, type Run } from "@/lib/api";
import { ms, pct, score, tokens } from "@/lib/format";
import { cn } from "@/lib/utils";

const CHANGE_STYLE: Record<CaseChange, { label: string; className: string }> = {
  regression: { label: "Regression", className: "bg-red-600 text-white" },
  fixed: { label: "Fixed", className: "bg-emerald-600 text-white" },
  still_failing: { label: "Still failing", className: "bg-amber-100 text-amber-800 dark:bg-amber-950 dark:text-amber-300" },
  still_passing: { label: "Still passing", className: "bg-muted text-muted-foreground" },
  only_in_a: { label: "Only in A", className: "bg-muted text-muted-foreground" },
  only_in_b: { label: "Only in B", className: "bg-muted text-muted-foreground" },
};

function signed(value: number | null, format: (v: number) => string): string {
  if (value === null) return "–";
  return `${value > 0 ? "+" : value < 0 ? "−" : "±"}${format(Math.abs(value))}`;
}

function runLabel(run: Run): string {
  return `#${run.id} · ${run.agent_name} · ${run.suite_name} · ${pct(run.pass_rate)}`;
}

function CompareView() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const a = params.get("a") ?? "";
  const b = params.get("b") ?? "";
  const [changesOnly, setChangesOnly] = useState(true);

  const runs = useSWR<Run[]>("/api/runs?status=completed&limit=200");
  const diff = useSWR<Comparison>(a && b ? `/api/compare${query({ a, b })}` : null);

  function pick(side: "a" | "b", value: string) {
    const next = new URLSearchParams(params.toString());
    next.set(side, value);
    router.replace(`${pathname}?${next.toString()}`);
  }

  const d = diff.data;
  const rows = (d?.cases ?? []).filter((c) => !changesOnly || c.change !== "still_passing");

  return (
    <>
      <PageHeader
        title="Compare runs"
        description="Pick a baseline (A) and a candidate (B): two versions of one agent, or two agents on the same suite."
      />
      <div className="mb-6 grid gap-3 md:grid-cols-2">
        {(["a", "b"] as const).map((side) => (
          <div key={side} className="grid gap-2">
            <Label>{side === "a" ? "A — baseline" : "B — candidate"}</Label>
            <Select value={side === "a" ? a : b} onValueChange={(v) => pick(side, v)}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Choose a finished run" />
              </SelectTrigger>
              <SelectContent>
                {runs.data?.map((run) => (
                  <SelectItem key={run.id} value={String(run.id)}>
                    {runLabel(run)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
        ))}
      </div>

      {diff.error && <ErrorAlert error={diff.error} />}
      {!a || !b ? (
        <EmptyState icon={GitCompareArrows} title="Choose two runs" description="Regressions (passed in A, failed in B) are listed first." />
      ) : !d ? (
        <LoadingRows rows={6} />
      ) : (
        <>
          {!d.same_suite && (
            <p className="mb-4 rounded-lg border border-amber-300 bg-amber-50 p-3 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
              These runs use different suites, so only cases with the same id are compared.
            </p>
          )}
          <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-6">
            <StatCard label="Regressions" value={d.regressions} tone={d.regressions ? "bad" : "good"} />
            <StatCard label="Fixes" value={d.fixes} tone={d.fixes ? "good" : "neutral"} />
            <StatCard
              label="Pass rate"
              value={signed(d.pass_rate_delta, (v) => pct(v, 1))}
              hint={`${pct(d.a.pass_rate)} → ${pct(d.b.pass_rate)}`}
              tone={d.pass_rate_delta === null || d.pass_rate_delta === 0 ? "neutral" : d.pass_rate_delta > 0 ? "good" : "bad"}
            />
            <StatCard label="Avg score" value={signed(d.avg_score_delta, (v) => v.toFixed(2))} hint={`${score(d.a.avg_score)} → ${score(d.b.avg_score)}`} />
            <StatCard
              label="Avg latency"
              value={signed(d.avg_latency_delta_ms, ms)}
              hint={`${ms(d.a.avg_latency_ms)} → ${ms(d.b.avg_latency_ms)}`}
              tone={d.avg_latency_delta_ms === null || d.avg_latency_delta_ms === 0 ? "neutral" : d.avg_latency_delta_ms < 0 ? "good" : "bad"}
            />
            <StatCard label="Tokens (cost)" value={signed(d.tokens_delta, tokens)} tone={d.tokens_delta > 0 ? "bad" : d.tokens_delta < 0 ? "good" : "neutral"} />
          </div>

          <div className="mb-3 flex items-center gap-2">
            <Switch id="changes" checked={changesOnly} onCheckedChange={setChangesOnly} />
            <Label htmlFor="changes">Hide cases that passed in both</Label>
          </div>
          <div className="overflow-x-auto rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Case</TableHead>
                  <TableHead>Change</TableHead>
                  <TableHead>A</TableHead>
                  <TableHead>B</TableHead>
                  <TableHead className="text-right">Score Δ</TableHead>
                  <TableHead className="text-right">Latency Δ</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((c) => (
                  <TableRow key={c.case_key}>
                    <TableCell className="max-w-xs">
                      <p className="font-mono text-xs font-medium">{c.case_key}</p>
                      <p className="truncate text-xs text-muted-foreground">{c.input}</p>
                    </TableCell>
                    <TableCell>
                      <Badge className={CHANGE_STYLE[c.change].className}>{CHANGE_STYLE[c.change].label}</Badge>
                    </TableCell>
                    <TableCell>
                      {c.a_status ? (
                        <Link href={`/runs/${d.a.id}/cases/${encodeURIComponent(c.case_key)}`}>
                          <CaseStatusBadge status={c.a_status as CaseStatus} />
                        </Link>
                      ) : (
                        "–"
                      )}
                    </TableCell>
                    <TableCell>
                      {c.b_status ? (
                        <Link href={`/runs/${d.b.id}/cases/${encodeURIComponent(c.case_key)}`}>
                          <CaseStatusBadge status={c.b_status as CaseStatus} />
                        </Link>
                      ) : (
                        "–"
                      )}
                    </TableCell>
                    <TableCell
                      className={cn(
                        "text-right tabular-nums",
                        (c.score_delta ?? 0) < 0 && "text-red-600 dark:text-red-400",
                        (c.score_delta ?? 0) > 0 && "text-emerald-600 dark:text-emerald-400",
                      )}
                    >
                      {signed(c.score_delta, (v) => v.toFixed(2))}
                    </TableCell>
                    <TableCell className="text-right tabular-nums">{signed(c.latency_delta_ms, ms)}</TableCell>
                  </TableRow>
                ))}
                {rows.length === 0 && (
                  <TableRow>
                    <TableCell colSpan={6} className="py-8 text-center text-muted-foreground">
                      No differences: every case passed in both runs.
                    </TableCell>
                  </TableRow>
                )}
              </TableBody>
            </Table>
          </div>
        </>
      )}
    </>
  );
}

export default function ComparePage() {
  // useSearchParams needs a Suspense boundary (Next.js renders this part in the browser).
  return (
    <Suspense fallback={<LoadingRows rows={6} />}>
      <CompareView />
    </Suspense>
  );
}
