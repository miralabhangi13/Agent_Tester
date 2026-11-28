"use client";

import { Activity } from "lucide-react";
import { useState } from "react";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader } from "@/components/common";
import { RunDialog } from "@/components/run-dialog";
import { RunsTable } from "@/components/runs-table";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { ACTIVE_STATUSES, query, type Agent, type Run, type SuiteSummary } from "@/lib/api";

const ALL = "all";

export default function RunsPage() {
  const [agent, setAgent] = useState(ALL);
  const [suite, setSuite] = useState(ALL);
  const [status, setStatus] = useState(ALL);
  const key = `/api/runs${query({
    agent_id: agent === ALL ? undefined : agent,
    suite_id: suite === ALL ? undefined : suite,
    status: status === ALL ? undefined : status,
    limit: 200,
  })}`;
  const runs = useSWR<Run[]>(key, {
    refreshInterval: (data) => (data?.some((r) => ACTIVE_STATUSES.includes(r.status)) ? 2000 : 0),
  });
  const agents = useSWR<Agent[]>("/api/agents");
  const suites = useSWR<SuiteSummary[]>("/api/suites");

  return (
    <>
      <PageHeader title="Runs" description="Every time a suite was run against an agent." actions={<RunDialog />} />
      <div className="mb-4 flex flex-wrap gap-2">
        <Select value={agent} onValueChange={setAgent}>
          <SelectTrigger className="w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All agents</SelectItem>
            {agents.data?.map((a) => (
              <SelectItem key={a.id} value={String(a.id)}>
                {a.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={suite} onValueChange={setSuite}>
          <SelectTrigger className="w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>All suites</SelectItem>
            {suites.data?.map((s) => (
              <SelectItem key={s.id} value={String(s.id)}>
                {s.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Select value={status} onValueChange={setStatus}>
          <SelectTrigger className="w-40">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value={ALL}>Any status</SelectItem>
            {["running", "completed", "failed", "interrupted", "cancelled", "queued"].map((s) => (
              <SelectItem key={s} value={s} className="capitalize">
                {s}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      {runs.error && <ErrorAlert error={runs.error} />}
      {runs.isLoading ? (
        <LoadingRows rows={6} />
      ) : runs.data?.length ? (
        <RunsTable runs={runs.data} />
      ) : (
        <EmptyState icon={Activity} title="No runs match" action={<RunDialog />} />
      )}
    </>
  );
}
