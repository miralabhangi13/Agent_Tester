"use client";

import { Suspense } from "react";
import { GitCompareArrows, RotateCcw, Search, Square, Trash2 } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useMemo, useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import {
  CaseStatusBadge,
  ErrorAlert,
  LoadingRows,
  PageHeader,
  RunStatusBadge,
  StatCard,
  errorMessage,
} from "@/components/common";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Progress } from "@/components/ui/progress";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ACTIVE_STATUSES, RESUMABLE_STATUSES, api, type CaseResult, type Run } from "@/lib/api";
import { dateTime, duration, ms, pct, score, tokens } from "@/lib/format";

type StatusFilter = "all" | "passed" | "failed" | "error";

/** The first failing check's reason: the most useful one-line explanation of a failure. */
function failureReason(result: CaseResult): string {
  if (result.status === "error") return result.error ?? "Agent call failed";
  const failed = result.scores.find((s) => !s.passed && !s.skipped);
  return failed ? `${failed.check_type}: ${failed.reason}` : "";
}

function RunView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const runId = Number(id);
  const run = useSWR<Run>(`/api/runs/${id}`, {
    refreshInterval: (data) => (data && ACTIVE_STATUSES.includes(data.status) ? 1500 : 0),
  });
  const active = !!run.data && ACTIVE_STATUSES.includes(run.data.status);
  const results = useSWR<CaseResult[]>(`/api/runs/${id}/results`, { refreshInterval: active ? 1500 : 0 });

  const [status, setStatus] = useState<StatusFilter>("all");
  const [tag, setTag] = useState("all");
  const [search, setSearch] = useState("");

  const tags = useMemo(() => [...new Set((results.data ?? []).flatMap((r) => r.tags))].sort(), [results.data]);
  const visible = (results.data ?? []).filter(
    (r) =>
      (status === "all" || r.status === status) &&
      (tag === "all" || r.tags.includes(tag)) &&
      (!search || `${r.case_key} ${r.input} ${r.output}`.toLowerCase().includes(search.toLowerCase())),
  );

  async function act(action: "resume" | "cancel" | "delete") {
    try {
      if (action === "resume") await api.resumeRun(runId);
      if (action === "cancel") await api.cancelRun(runId);
      if (action === "delete") {
        if (!window.confirm(`Delete run #${runId}?`)) return;
        await api.deleteRun(runId);
        toast.success("Run deleted");
        router.push("/runs");
        return;
      }
      toast.success(action === "resume" ? "Run resumed" : "Run cancelled");
      await Promise.all([run.mutate(), results.mutate()]);
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  if (run.error) return <ErrorAlert error={run.error} title="Could not load the run" />;
  if (!run.data) return <LoadingRows rows={8} />;
  const r = run.data;
  const progress = r.total_cases ? (r.completed_cases / r.total_cases) * 100 : 0;

  return (
    <>
      <PageHeader
        title={`Run #${r.id}`}
        description={
          <>
            <Link href="/agents" className="font-medium text-foreground hover:underline">
              {r.agent_name}
            </Link>{" "}
            on{" "}
            <Link href={`/suites/${r.suite_id}`} className="font-medium text-foreground hover:underline">
              {r.suite_name}
            </Link>{" "}
            · started {dateTime(r.started_at ?? r.created_at)} · took {duration(r.started_at, r.finished_at)}
          </>
        }
        actions={
          <>
            {RESUMABLE_STATUSES.includes(r.status) && (
              <Button onClick={() => act("resume")}>
                <RotateCcw /> Resume
              </Button>
            )}
            {active && (
              <Button variant="outline" onClick={() => act("cancel")}>
                <Square /> Cancel
              </Button>
            )}
            <Button variant="outline" asChild>
              <Link href={`/compare?a=${r.id}`}>
                <GitCompareArrows /> Compare
              </Link>
            </Button>
            <Button variant="ghost" size="icon" aria-label="Delete run" onClick={() => act("delete")}>
              <Trash2 />
            </Button>
          </>
        }
      />

      <div className="mb-6 flex items-center gap-3">
        <RunStatusBadge status={r.status} />
        <Progress value={progress} className="h-2 flex-1" />
        <span className="text-sm text-muted-foreground tabular-nums">
          {r.completed_cases}/{r.total_cases} cases
        </span>
      </div>

      {r.error && (
        <Alert className="mb-6">
          <AlertTitle>Run {r.status}</AlertTitle>
          <AlertDescription>{r.error}</AlertDescription>
        </Alert>
      )}

      <div className="mb-6 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <StatCard
          label="Pass rate"
          value={pct(r.pass_rate)}
          hint={`${r.passed} pass · ${r.failed} fail · ${r.errored} error`}
          tone={r.pass_rate === null ? "neutral" : r.pass_rate >= 0.8 ? "good" : r.pass_rate < 0.5 ? "bad" : "neutral"}
        />
        <StatCard label="Avg score" value={score(r.avg_score)} />
        <StatCard label="Avg latency" value={ms(r.avg_latency_ms)} />
        <StatCard label="Tokens in / out" value={`${tokens(r.input_tokens)} / ${tokens(r.output_tokens)}`} />
        <StatCard label="LLM judge" value={r.judge_enabled ? "On" : "Off"} />
      </div>

      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Tabs value={status} onValueChange={(v) => setStatus(v as StatusFilter)}>
          <TabsList>
            <TabsTrigger value="all">All ({results.data?.length ?? 0})</TabsTrigger>
            <TabsTrigger value="passed">Passed ({r.passed})</TabsTrigger>
            <TabsTrigger value="failed">Failed ({r.failed})</TabsTrigger>
            <TabsTrigger value="error">Errors ({r.errored})</TabsTrigger>
          </TabsList>
        </Tabs>
        <Select value={tag} onValueChange={setTag}>
          <SelectTrigger className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="all">All tags</SelectItem>
            {tags.map((t) => (
              <SelectItem key={t} value={t}>
                {t}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <div className="relative ml-auto w-full sm:w-64">
          <Search className="absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search cases…" className="pl-8" />
        </div>
      </div>

      {results.isLoading ? (
        <LoadingRows />
      ) : (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Case</TableHead>
                <TableHead>Status</TableHead>
                <TableHead className="text-right">Score</TableHead>
                <TableHead className="text-right">Latency</TableHead>
                <TableHead>Why it failed</TableHead>
                <TableHead>Tags</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {visible.map((result) => (
                <TableRow
                  key={result.id}
                  className="cursor-pointer"
                  onClick={() => router.push(`/runs/${r.id}/cases/${encodeURIComponent(result.case_key)}`)}
                >
                  <TableCell className="font-mono text-xs font-medium">{result.case_key}</TableCell>
                  <TableCell>
                    <CaseStatusBadge status={result.status} />
                  </TableCell>
                  <TableCell className="text-right tabular-nums">{score(result.score)}</TableCell>
                  <TableCell className="text-right tabular-nums">{ms(result.latency_ms)}</TableCell>
                  <TableCell className="max-w-md truncate text-muted-foreground">{failureReason(result)}</TableCell>
                  <TableCell>
                    <div className="flex flex-wrap gap-1">
                      {result.tags.map((t) => (
                        <Badge key={t} variant="outline">
                          {t}
                        </Badge>
                      ))}
                    </div>
                  </TableCell>
                </TableRow>
              ))}
              {visible.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="py-8 text-center text-muted-foreground">
                    {active ? "Waiting for the first results…" : "No cases match the filters."}
                  </TableCell>
                </TableRow>
              )}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}

export default function RunPage() {
  // useParams reads the URL, which is only known at request time: Next.js needs a Suspense
  // boundary so it can prerender the fallback and stream this part in.
  return (
    <Suspense fallback={<LoadingRows rows={8} />}>
      <RunView />
    </Suspense>
  );
}
