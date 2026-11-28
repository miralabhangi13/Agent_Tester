"use client";

import { CheckCircle2, Save, XCircle } from "lucide-react";
import { useEffect, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Textarea } from "@/components/ui/textarea";
import { api, type ValidateResult } from "@/lib/api";
import { cn } from "@/lib/utils";

export const SUITE_TEMPLATE = `name: my-suite
description: What this suite checks.
agent_defaults: { timeout_s: 30 }
cases:
  - id: refund-policy
    input: "What is your refund policy for damaged items?"
    expected: "Mentions the 30-day window and photo proof"
    checks:
      - { type: contains, value: "30 days" }
      - { type: tool_called, value: policy_lookup }
      - { type: max_steps, value: 6 }
      - { type: llm_judge, rubric: "correctness, helpfulness", pass_threshold: 0.7 }
    tags: [policy]
`;

const CHECK_TYPES = [
  "contains",
  "not_contains",
  "regex",
  "equals",
  "json_schema",
  "max_steps",
  "max_latency_ms",
  "tool_called",
  "tool_not_called",
  "tool_order",
  "trajectory",
  "safety",
  "llm_judge",
];

/** YAML editor that validates on the server as you type (debounced by 400 ms). */
export function SuiteEditor({
  initialYaml,
  saving,
  onSave,
}: {
  initialYaml: string;
  saving: boolean;
  onSave: (yaml: string) => void;
}) {
  const [yaml, setYaml] = useState(initialYaml);
  const [result, setResult] = useState<ValidateResult | null>(null);

  useEffect(() => {
    // Wait until typing pauses, then validate. The cleanup cancels the previous timer.
    const timer = setTimeout(() => {
      api.validateSuite(yaml).then(setResult).catch(() => setResult(null));
    }, 400);
    return () => clearTimeout(timer);
  }, [yaml]);

  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_320px]">
      <div className="flex flex-col gap-2">
        <Textarea
          value={yaml}
          onChange={(e) => setYaml(e.target.value)}
          spellCheck={false}
          className="min-h-[520px] font-mono text-xs leading-5"
          aria-label="Suite YAML"
        />
        <div className="flex justify-end">
          <Button onClick={() => onSave(yaml)} disabled={saving || result?.valid === false}>
            <Save /> {saving ? "Saving…" : "Save suite"}
          </Button>
        </div>
      </div>

      <div className="flex flex-col gap-4">
        <Card size="sm">
          <CardHeader>
            <CardTitle className="flex items-center gap-2">
              {result?.valid ? (
                <CheckCircle2 className="size-4 text-emerald-600" />
              ) : (
                <XCircle className={cn("size-4", result ? "text-red-600" : "text-muted-foreground")} />
              )}
              Validation
            </CardTitle>
          </CardHeader>
          <CardContent className="text-sm">
            {!result && <p className="text-muted-foreground">Checking…</p>}
            {result?.valid && (
              <p>
                {result.message}: {result.case_count} cases, {result.check_count} checks.
              </p>
            )}
            {result && !result.valid && (
              <div className="text-red-700 dark:text-red-400">
                <p className="font-medium">{result.message}</p>
                <ul className="mt-2 flex flex-col gap-1 font-mono text-xs">
                  {result.errors.map((error) => (
                    <li key={error}>• {error}</li>
                  ))}
                </ul>
              </div>
            )}
          </CardContent>
        </Card>

        <Card size="sm">
          <CardHeader>
            <CardTitle>Check types</CardTitle>
          </CardHeader>
          <CardContent className="flex flex-wrap gap-1">
            {CHECK_TYPES.map((type) => (
              <Badge key={type} variant="outline" className="font-mono">
                {type}
              </Badge>
            ))}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}
