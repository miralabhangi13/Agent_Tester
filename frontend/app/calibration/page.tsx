"use client";

import { Scale, ThumbsDown, ThumbsUp } from "lucide-react";
import Link from "next/link";
import { toast } from "sonner";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader, StatCard, errorMessage } from "@/components/common";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Progress } from "@/components/ui/progress";
import { api, type Calibration } from "@/lib/api";
import { pct, score } from "@/lib/format";

const TARGET = 30;

function Verdict({ passed }: { passed: boolean }) {
  return <Badge variant={passed ? "secondary" : "destructive"}>{passed ? "pass" : "fail"}</Badge>;
}

export default function CalibrationPage() {
  const { data, error, isLoading, mutate } = useSWR<Calibration>("/api/calibration");

  async function label(resultId: number, passed: boolean) {
    try {
      await api.setLabel(resultId, { passed });
      await mutate();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  if (error) return <ErrorAlert error={error} />;
  if (isLoading || !data) return <LoadingRows rows={8} />;
  const c = data.confusion;

  return (
    <>
      <PageHeader
        title="Judge calibration"
        description="Can we trust the LLM judge? Label results yourself and see how often the judge agrees with you."
      />

      {data.labelled === 0 && data.to_label.length === 0 ? (
        <EmptyState
          icon={Scale}
          title="No judged results yet"
          description="Run a suite that has llm_judge checks (e.g. 'basics') with the LLM judge switched on, then come back to label the results."
        />
      ) : (
        <div className="flex flex-col gap-6">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <StatCard label="Labelled" value={`${data.labelled}/${TARGET}`} hint="aim for about 30" />
            <StatCard label="Accuracy" value={pct(data.accuracy)} hint={`${data.agree} of ${data.labelled} agree`} />
            <StatCard
              label="Cohen's kappa"
              value={data.kappa === null ? "–" : data.kappa.toFixed(2)}
              hint={data.kappa_meaning}
              tone={data.kappa === null ? "neutral" : data.kappa >= 0.6 ? "good" : data.kappa < 0.2 ? "bad" : "neutral"}
            />
            <StatCard label="Disagreements" value={data.disagreements.length} tone={data.disagreements.length ? "bad" : "good"} />
          </div>
          <Progress value={Math.min(100, (data.labelled / TARGET) * 100)} className="h-2" />

          <div className="grid gap-4 lg:grid-cols-[320px_1fr]">
            <Card>
              <CardHeader>
                <CardTitle>Confusion matrix</CardTitle>
                <CardDescription>Rows: judge. Columns: you.</CardDescription>
              </CardHeader>
              <CardContent>
                <table className="w-full text-center text-sm tabular-nums">
                  <thead>
                    <tr className="text-xs text-muted-foreground">
                      <th />
                      <th className="pb-2">You: pass</th>
                      <th className="pb-2">You: fail</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <th className="pr-2 text-right text-xs font-normal text-muted-foreground">Judge: pass</th>
                      <td className="rounded-md bg-emerald-100 p-3 font-semibold dark:bg-emerald-950">{c.judge_pass_human_pass}</td>
                      <td className="rounded-md bg-red-100 p-3 font-semibold dark:bg-red-950">{c.judge_pass_human_fail}</td>
                    </tr>
                    <tr>
                      <th className="pr-2 text-right text-xs font-normal text-muted-foreground">Judge: fail</th>
                      <td className="rounded-md bg-red-100 p-3 font-semibold dark:bg-red-950">{c.judge_fail_human_pass}</td>
                      <td className="rounded-md bg-emerald-100 p-3 font-semibold dark:bg-emerald-950">{c.judge_fail_human_fail}</td>
                    </tr>
                  </tbody>
                </table>
                <p className="mt-3 text-xs text-muted-foreground">
                  Kappa corrects accuracy for agreement by chance: a judge that always says &ldquo;pass&rdquo; can have high accuracy but a kappa near 0.
                </p>
              </CardContent>
            </Card>

            <Card>
              <CardHeader>
                <CardTitle>Where the judge and you disagree</CardTitle>
              </CardHeader>
              <CardContent className="flex flex-col gap-3">
                {data.disagreements.length === 0 && <p className="text-sm text-muted-foreground">No disagreements so far.</p>}
                {data.disagreements.map((d) => (
                  <div key={d.result_id} className="rounded-lg border p-3 text-sm">
                    <div className="mb-1 flex flex-wrap items-center gap-2">
                      <Link href={`/runs/${d.run_id}/cases/${encodeURIComponent(d.case_key)}`} className="font-mono text-xs font-medium hover:underline">
                        run #{d.run_id} · {d.case_key}
                      </Link>
                      <span className="text-xs text-muted-foreground">judge</span> <Verdict passed={d.judge_passed} />
                      <span className="text-xs text-muted-foreground">({score(d.judge_score)}) you</span> <Verdict passed={d.human_passed} />
                    </div>
                    <p className="text-muted-foreground">Judge: {d.judge_reason}</p>
                    {d.note && <p className="text-muted-foreground">You: {d.note}</p>}
                  </div>
                ))}
              </CardContent>
            </Card>
          </div>

          <Card>
            <CardHeader>
              <CardTitle>Label more results</CardTitle>
              <CardDescription>Judged results without your label. Open one to read the full trace first, or label straight from here.</CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col divide-y">
              {data.to_label.length === 0 && <p className="text-sm text-muted-foreground">Everything judged has been labelled.</p>}
              {data.to_label.map((t) => (
                <div key={t.result_id} className="flex flex-col gap-2 py-3 sm:flex-row sm:items-center">
                  <div className="min-w-0 flex-1">
                    <Link href={`/runs/${t.run_id}/cases/${encodeURIComponent(t.case_key)}`} className="font-mono text-xs font-medium hover:underline">
                      run #{t.run_id} · {t.case_key}
                    </Link>
                    <p className="truncate text-sm text-muted-foreground">{t.input}</p>
                  </div>
                  <span className="text-xs text-muted-foreground">
                    judge says <Verdict passed={t.judge_passed} /> ({score(t.judge_score)})
                  </span>
                  <div className="flex gap-1">
                    <Button size="sm" variant="outline" onClick={() => label(t.result_id, true)}>
                      <ThumbsUp /> Pass
                    </Button>
                    <Button size="sm" variant="outline" onClick={() => label(t.result_id, false)}>
                      <ThumbsDown /> Fail
                    </Button>
                  </div>
                </div>
              ))}
            </CardContent>
          </Card>
        </div>
      )}
    </>
  );
}
