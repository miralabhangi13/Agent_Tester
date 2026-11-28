"use client";

import { ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";

import { errorMessage } from "@/components/common";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { api, type CaseResult } from "@/lib/api";
import { timeAgo } from "@/lib/format";

/** A person's own pass/fail verdict on this result. Used to check the LLM judge. */
export function HumanLabelCard({ result, onSaved }: { result: CaseResult; onSaved: () => void }) {
  const label = result.human_label;
  const [note, setNote] = useState(label?.note ?? "");
  const [busy, setBusy] = useState(false);
  const judged = result.scores.some((s) => s.check_type === "llm_judge" && !s.skipped);

  async function save(passed: boolean | null) {
    setBusy(true);
    try {
      if (passed === null) await api.clearLabel(result.id);
      else await api.setLabel(result.id, { passed, note });
      toast.success(passed === null ? "Label removed" : `Labelled as ${passed ? "pass" : "fail"}`);
      onSaved();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>Your verdict</CardTitle>
        <CardDescription>
          {judged
            ? "Label this answer yourself. Judge calibration compares your labels with the LLM judge."
            : "This case has no LLM judge score, so it won't count for calibration (you can still label it)."}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3">
        <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional note, e.g. 'missed the photo requirement'" />
        <div className="flex flex-wrap items-center gap-2">
          <Button variant={label?.passed === true ? "default" : "outline"} disabled={busy} onClick={() => save(true)}>
            <ThumbsUp /> Pass
          </Button>
          <Button variant={label?.passed === false ? "destructive" : "outline"} disabled={busy} onClick={() => save(false)}>
            <ThumbsDown /> Fail
          </Button>
          {label && (
            <>
              <Button variant="ghost" size="sm" disabled={busy} onClick={() => save(null)}>
                <X /> Clear
              </Button>
              <span className="text-xs text-muted-foreground">labelled {timeAgo(label.updated_at)}</span>
            </>
          )}
        </div>
      </CardContent>
    </Card>
  );
}
