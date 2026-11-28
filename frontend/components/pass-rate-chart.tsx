"use client";

import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import type { Run } from "@/lib/api";
import { AXIS_TICK, TOOLTIP_STYLE, agentColor, legendText } from "@/lib/chart";

type Row = { label: string } & Record<string, number | string>;

/** Pass rate (%) of finished runs of ONE suite over time, one line per agent.
 *  (Mixing suites in one line would compare different tests, so a suite filter sits above.) */
export function PassRateChart({ runs }: { runs: Run[] }) {
  const finished = runs
    .filter((run) => run.pass_rate !== null && run.status === "completed")
    .sort((a, b) => a.created_at.localeCompare(b.created_at));

  const suiteCounts = new Map<string, number>();
  finished.forEach((run) => suiteCounts.set(run.suite_name, (suiteCounts.get(run.suite_name) ?? 0) + 1));
  const suites = [...suiteCounts.keys()].sort();
  const busiest = [...suiteCounts.entries()].sort((a, b) => b[1] - a[1])[0]?.[0] ?? "";
  const [picked, setPicked] = useState<string | null>(null);
  const suite = picked && suiteCounts.has(picked) ? picked : busiest;

  const inSuite = finished.filter((run) => run.suite_name === suite).slice(-30);
  const agents = [...new Map(inSuite.map((run) => [run.agent_name, run.agent_id])).entries()].sort((a, b) => a[1] - b[1]);
  const rows: Row[] = inSuite.map((run) => ({
    label: `#${run.id}`,
    [run.agent_name]: Math.round((run.pass_rate ?? 0) * 100),
  }));

  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-center gap-2 text-sm">
        <span className="text-muted-foreground">Suite</span>
        <Select value={suite} onValueChange={setPicked}>
          <SelectTrigger size="sm" className="w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {suites.map((name) => (
              <SelectItem key={name} value={name}>
                {name} ({suiteCounts.get(name)} runs)
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>
      <ResponsiveContainer width="100%" height={260}>
        <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: -16 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="var(--border)" vertical={false} />
          <XAxis dataKey="label" tick={AXIS_TICK} stroke="var(--border)" />
          <YAxis domain={[0, 100]} unit="%" tick={AXIS_TICK} stroke="var(--border)" />
          <Tooltip
            contentStyle={TOOLTIP_STYLE}
            cursor={{ stroke: "var(--muted-foreground)", strokeDasharray: "3 3" }}
            formatter={(value) => `${value}%`}
            labelFormatter={(label) => `Run ${label} · ${suite}`}
          />
          <Legend wrapperStyle={{ fontSize: 12 }} formatter={legendText} />
          {agents.map(([name, id]) => (
            <Line
              key={name}
              type="monotone"
              dataKey={name}
              stroke={agentColor(id)}
              strokeWidth={2}
              dot={{ r: 4, strokeWidth: 2, stroke: "var(--card)", fill: agentColor(id) }}
              activeDot={{ r: 6, strokeWidth: 2, stroke: "var(--card)" }}
              connectNulls
              isAnimationActive={false}
            />
          ))}
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}
