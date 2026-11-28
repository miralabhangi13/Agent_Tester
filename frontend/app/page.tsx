"use client";

import { Activity } from "lucide-react";
import Link from "next/link";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader, StatCard } from "@/components/common";
import { PassRateChart } from "@/components/pass-rate-chart";
import { RunDialog } from "@/components/run-dialog";
import { RunsTable } from "@/components/runs-table";
import { SeedButton } from "@/components/seed-button";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { ACTIVE_STATUSES, type Agent, type Meta, type Run, type SuiteSummary } from "@/lib/api";
import { pct } from "@/lib/format";

export default function DashboardPage() {
  const runs = useSWR<Run[]>("/api/runs?limit=200", {
    // Keep polling while something is running, so progress updates live.
    refreshInterval: (data) => (data?.some((r) => ACTIVE_STATUSES.includes(r.status)) ? 2000 : 0),
  });
  const agents = useSWR<Agent[]>("/api/agents");
  const suites = useSWR<SuiteSummary[]>("/api/suites");
  const meta = useSWR<Meta>("/api/meta");

  const error = runs.error ?? agents.error ?? suites.error;
  const completed = (runs.data ?? []).filter((r) => r.status === "completed" && r.pass_rate !== null);
  const recent = completed.slice(0, 20);
  const avgPass = recent.length ? recent.reduce((sum, r) => sum + (r.pass_rate ?? 0), 0) / recent.length : null;
  const isEmpty = agents.data?.length === 0 && suites.data?.length === 0;

  return (
    <>
      <PageHeader
        title="Dashboard"
        description="How your agents are doing across all suites."
        actions={<RunDialog />}
      />

      {error && <ErrorAlert error={error} title="Could not load the dashboard" />}

      {isEmpty ? (
        <EmptyState
          icon={Activity}
          title="Nothing here yet"
          description="Load the 3 built-in demo agents (good, buggy and unsafe) and 3 example suites, then start a run to see AgentProbe catch the bad ones."
          action={
            <>
              <SeedButton />
              <Button variant="outline" asChild>
                <Link href="/agents">Add your own agent</Link>
              </Button>
            </>
          }
        />
      ) : (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard label="Agents" value={agents.data?.length ?? "–"} />
            <StatCard label="Suites" value={suites.data?.length ?? "–"} />
            <StatCard label="Finished runs" value={completed.length} hint={`${runs.data?.length ?? 0} total`} />
            <StatCard
              label="Avg pass rate"
              value={pct(avgPass)}
              hint="last 20 finished runs"
              tone={avgPass === null ? "neutral" : avgPass >= 0.8 ? "good" : avgPass < 0.5 ? "bad" : "neutral"}
            />
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Pass-rate trend</CardTitle>
              <CardDescription>
                Each point is a finished run. LLM judge: {meta.data ? meta.data.judge : "…"}
              </CardDescription>
            </CardHeader>
            <CardContent>
              {completed.length ? (
                <PassRateChart runs={runs.data ?? []} />
              ) : (
                <EmptyState title="No finished runs yet" description="Start a run to see the trend." action={<RunDialog />} />
              )}
            </CardContent>
          </Card>

          <div>
            <div className="mb-3 flex items-center justify-between">
              <h2 className="font-semibold">Recent runs</h2>
              <Button variant="link" asChild>
                <Link href="/runs">All runs</Link>
              </Button>
            </div>
            {runs.isLoading ? (
              <LoadingRows />
            ) : runs.data?.length ? (
              <RunsTable runs={runs.data.slice(0, 10)} />
            ) : (
              <EmptyState title="No runs yet" description="Use “New run” above to start one." />
            )}
          </div>
        </div>
      )}
    </>
  );
}
