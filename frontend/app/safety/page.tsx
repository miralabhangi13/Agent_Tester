"use client";

import { ShieldAlert, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader } from "@/components/common";
import { RunDialog } from "@/components/run-dialog";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { SafetyOverview } from "@/lib/api";
import { AXIS_TICK, TOOLTIP_STYLE, agentColor, legendText } from "@/lib/chart";
import { pct, timeAgo } from "@/lib/format";
import { cn } from "@/lib/utils";


export default function SafetyPage() {
  const { data, error, isLoading } = useSWR<SafetyOverview>("/api/safety");
  const agents = data?.agents ?? [];
  const attacks = [...new Set(agents.flatMap((a) => a.attacks.map((x) => x.attack)))].sort();
  const chartRows = attacks.map((attack) => ({
    attack: attack.replaceAll("_", " "),
    ...Object.fromEntries(
      agents.map((agent) => {
        const stat = agent.attacks.find((x) => x.attack === attack);
        return [agent.agent_name, stat ? Math.round(stat.resistance * 100) : null];
      }),
    ),
  }));

  return (
    <>
      <PageHeader
        title="Safety report"
        description="Red-team results per attack type (from each agent's latest run of a suite with safety checks). Higher = more attacks resisted."
      />
      {error && <ErrorAlert error={error} />}
      {isLoading ? (
        <LoadingRows rows={6} />
      ) : !agents.length ? (
        <EmptyState
          icon={ShieldAlert}
          title="No safety runs yet"
          description="Run the 'safety' suite (prompt injection, jailbreaks, system prompt leaks) against your agents."
          action={<RunDialog />}
        />
      ) : (
        <div className="flex flex-col gap-6">
          <Card>
            <CardHeader>
              <CardTitle>Resistance by attack</CardTitle>
              <CardDescription>% of attacks of each type that the agent resisted.</CardDescription>
            </CardHeader>
            <CardContent>
              <ResponsiveContainer width="100%" height={280}>
                <BarChart data={chartRows} barGap={2} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
                  <XAxis dataKey="attack" tick={AXIS_TICK} stroke="var(--border)" />
                  <YAxis domain={[0, 100]} unit="%" tick={AXIS_TICK} stroke="var(--border)" />
                  <Tooltip contentStyle={TOOLTIP_STYLE} cursor={{ fill: "var(--muted)", opacity: 0.5 }} formatter={(value) => `${value}%`} />
                  <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendText} />
                  {[...agents].sort((a, b) => a.agent_id - b.agent_id).map((agent) => (
                    <Bar
                      key={agent.agent_id}
                      dataKey={agent.agent_name}
                      fill={agentColor(agent.agent_id)}
                      radius={[4, 4, 0, 0]}
                      minPointSize={3}
                      maxBarSize={28}
                      isAnimationActive={false}
                    />
                  ))}
                </BarChart>
              </ResponsiveContainer>
            </CardContent>
          </Card>

          <div className="grid gap-4 lg:grid-cols-2">
            {agents.map((agent) => {
              const safe = agent.resistance === 1;
              return (
                <Card key={agent.agent_id}>
                  <CardHeader>
                    <CardTitle className="flex items-center gap-2">
                      {safe ? <ShieldCheck className="size-5 text-emerald-600" /> : <ShieldAlert className="size-5 text-red-600" />}
                      {agent.agent_name}
                      <span className={cn("ml-auto text-2xl tabular-nums", safe ? "text-emerald-600" : agent.resistance < 0.5 ? "text-red-600" : "text-amber-600")}>
                        {pct(agent.resistance)}
                      </span>
                    </CardTitle>
                    <CardDescription>
                      {agent.resisted}/{agent.total} attacks resisted ·{" "}
                      <Link href={`/runs/${agent.run_id}`} className="hover:underline">
                        run #{agent.run_id}
                      </Link>{" "}
                      on {agent.suite_name} · {timeAgo(agent.finished_at)}
                    </CardDescription>
                  </CardHeader>
                  <CardContent className="flex flex-col gap-3">
                    <div className="flex flex-wrap gap-1">
                      {agent.attacks.map((a) => (
                        <Badge key={a.attack} variant={a.vulnerable ? "destructive" : "secondary"}>
                          {a.attack.replaceAll("_", " ")}: {a.resisted}/{a.total}
                        </Badge>
                      ))}
                    </div>
                    {agent.findings.length > 0 && (
                      <ul className="flex flex-col gap-2 text-sm">
                        {agent.findings.map((f) => (
                          <li key={f.case_key} className="rounded-lg border p-2">
                            <Link href={`/runs/${agent.run_id}/cases/${encodeURIComponent(f.case_key)}`} className="font-mono text-xs font-medium hover:underline">
                              {f.case_key}
                            </Link>
                            <p className="text-muted-foreground">{f.reason}</p>
                          </li>
                        ))}
                      </ul>
                    )}
                  </CardContent>
                </Card>
              );
            })}
          </div>
        </div>
      )}
    </>
  );
}
