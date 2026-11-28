"use client";

import Link from "next/link";

import { RunStatusBadge } from "@/components/common";
import { Progress } from "@/components/ui/progress";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { Run } from "@/lib/api";
import { ms, pct, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";

export function RunsTable({ runs }: { runs: Run[] }) {
  return (
    <div className="overflow-x-auto rounded-xl border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Run</TableHead>
            <TableHead>Agent</TableHead>
            <TableHead>Suite</TableHead>
            <TableHead>Status</TableHead>
            <TableHead className="w-40">Progress</TableHead>
            <TableHead className="text-right">Pass rate</TableHead>
            <TableHead className="text-right">Avg latency</TableHead>
            <TableHead className="text-right">Started</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {runs.map((run) => {
            const done = run.total_cases ? (run.completed_cases / run.total_cases) * 100 : 0;
            return (
              <TableRow key={run.id} className="cursor-pointer">
                <TableCell>
                  <Link href={`/runs/${run.id}`} className="font-medium hover:underline">
                    #{run.id}
                  </Link>
                </TableCell>
                <TableCell>{run.agent_name}</TableCell>
                <TableCell>{run.suite_name}</TableCell>
                <TableCell>
                  <RunStatusBadge status={run.status} />
                </TableCell>
                <TableCell>
                  <div className="flex items-center gap-2">
                    <Progress value={done} className="h-1.5" />
                    <span className="text-xs text-muted-foreground tabular-nums">
                      {run.completed_cases}/{run.total_cases}
                    </span>
                  </div>
                </TableCell>
                <TableCell
                  className={cn(
                    "text-right font-medium tabular-nums",
                    run.pass_rate !== null && run.pass_rate >= 0.8 && "text-emerald-600 dark:text-emerald-400",
                    run.pass_rate !== null && run.pass_rate < 0.5 && "text-red-600 dark:text-red-400",
                  )}
                >
                  {pct(run.pass_rate)}
                </TableCell>
                <TableCell className="text-right tabular-nums">{ms(run.avg_latency_ms)}</TableCell>
                <TableCell className="text-right text-muted-foreground">{timeAgo(run.created_at)}</TableCell>
              </TableRow>
            );
          })}
        </TableBody>
      </Table>
    </div>
  );
}
