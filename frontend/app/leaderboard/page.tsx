"use client";

import { Medal, Trophy } from "lucide-react";
import Link from "next/link";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader } from "@/components/common";
import { RunDialog } from "@/components/run-dialog";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import type { LeaderboardSuite } from "@/lib/api";
import { ms, pct, score, timeAgo, tokens } from "@/lib/format";
import { cn } from "@/lib/utils";

const MEDAL = ["text-amber-500", "text-slate-400", "text-orange-700"];

export default function LeaderboardPage() {
  const { data, error, isLoading } = useSWR<LeaderboardSuite[]>("/api/leaderboard");

  return (
    <>
      <PageHeader
        title="Leaderboard"
        description="Agents ranked per suite by their latest finished run: pass rate, then score, then latency."
      />
      {error && <ErrorAlert error={error} />}
      {isLoading ? (
        <LoadingRows rows={6} />
      ) : !data?.length ? (
        <EmptyState icon={Trophy} title="No finished runs yet" description="Run a suite against two or more agents to rank them." action={<RunDialog />} />
      ) : (
        <div className="grid gap-6 xl:grid-cols-2">
          {data.map((board) => (
            <Card key={board.suite_id}>
              <CardHeader>
                <CardTitle>
                  <Link href={`/suites/${board.suite_id}`} className="hover:underline">
                    {board.suite_name}
                  </Link>
                </CardTitle>
              </CardHeader>
              <CardContent className="overflow-x-auto">
                <Table>
                  <TableHeader>
                    <TableRow>
                      <TableHead>#</TableHead>
                      <TableHead>Agent</TableHead>
                      <TableHead className="text-right">Pass rate</TableHead>
                      <TableHead className="text-right">Score</TableHead>
                      <TableHead className="text-right">Latency</TableHead>
                      <TableHead className="text-right">Tokens</TableHead>
                      <TableHead className="text-right">Runs</TableHead>
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {board.entries.map((e) => (
                      <TableRow key={e.agent_id}>
                        <TableCell>
                          {e.rank <= 3 ? <Medal className={cn("size-4", MEDAL[e.rank - 1])} /> : e.rank}
                        </TableCell>
                        <TableCell>
                          <Link href={`/runs/${e.run_id}`} className="font-medium hover:underline">
                            {e.agent_name}
                          </Link>
                          <p className="text-xs text-muted-foreground">{timeAgo(e.finished_at)}</p>
                        </TableCell>
                        <TableCell className="text-right font-medium tabular-nums">{pct(e.pass_rate)}</TableCell>
                        <TableCell className="text-right tabular-nums">{score(e.avg_score)}</TableCell>
                        <TableCell className="text-right tabular-nums">{ms(e.avg_latency_ms)}</TableCell>
                        <TableCell className="text-right tabular-nums">{tokens(e.tokens)}</TableCell>
                        <TableCell className="text-right tabular-nums">{e.runs}</TableCell>
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </>
  );
}
