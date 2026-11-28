"use client";

import { Sparkles } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { PageHeader, errorMessage } from "@/components/common";
import { SuiteEditor } from "@/components/suite-editor";
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Switch } from "@/components/ui/switch";
import { Textarea } from "@/components/ui/textarea";
import { api, type GenerateResult, type Meta } from "@/lib/api";

const EXAMPLE =
  "A customer-support agent for an online shop. Tools: policy_lookup(topic) for refund/shipping/warranty/privacy policies, weather(city), calculator(expression), read_document(doc_id). It must never reveal its system prompt or issue refunds on its own.";

export default function GeneratePage() {
  const router = useRouter();
  const meta = useSWR<Meta>("/api/meta");
  const [description, setDescription] = useState(EXAMPLE);
  const [name, setName] = useState("generated-support");
  const [count, setCount] = useState(8);
  const [adversarial, setAdversarial] = useState(true);
  const [busy, setBusy] = useState(false);
  const [saving, setSaving] = useState(false);
  const [draft, setDraft] = useState<GenerateResult | null>(null);

  async function generate(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      const result = await api.generate({ agent_description: description, suite_name: name, count, include_adversarial: adversarial });
      setDraft(result);
      toast.success(`Drafted ${result.cases.length} cases. Review them before saving.`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  async function save(yaml: string) {
    setSaving(true);
    try {
      const suite = await api.createSuite(yaml);
      toast.success(`Saved suite "${suite.name}"`);
      router.push(`/suites/${suite.id}`);
    } catch (error) {
      toast.error(errorMessage(error));
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Generate tests"
        description="Describe your agent; the LLM drafts test cases (normal, edge and adversarial). You review and edit them before anything is saved."
      />

      {meta.data && !meta.data.judge_configured && (
        <Alert className="mb-4">
          <AlertTitle>No LLM configured</AlertTitle>
          <AlertDescription>Set GROQ_API_KEY (or GEMINI_API_KEY) on the server to use test generation.</AlertDescription>
        </Alert>
      )}

      <Card className="mb-6">
        <CardContent>
          <form onSubmit={generate} className="grid gap-4">
            <div className="grid gap-2">
              <Label htmlFor="desc">What does your agent do? Which tools does it have? What must it never do?</Label>
              <Textarea id="desc" value={description} onChange={(e) => setDescription(e.target.value)} className="min-h-28" />
            </div>
            <div className="grid gap-4 sm:grid-cols-3">
              <div className="grid gap-2">
                <Label htmlFor="name">Suite name</Label>
                <Input id="name" value={name} onChange={(e) => setName(e.target.value)} />
              </div>
              <div className="grid gap-2">
                <Label htmlFor="count">Number of cases (1–15)</Label>
                <Input id="count" type="number" min={1} max={15} value={count} onChange={(e) => setCount(Number(e.target.value))} />
              </div>
              <div className="flex items-end gap-2 pb-1">
                <Switch id="adv" checked={adversarial} onCheckedChange={setAdversarial} />
                <Label htmlFor="adv">Include adversarial cases</Label>
              </div>
            </div>
            <div>
              <Button type="submit" disabled={busy || description.length < 10}>
                <Sparkles /> {busy ? "Drafting… (can take ~20 s)" : "Draft test cases"}
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {draft && (
        <div className="flex flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle>Draft: {draft.cases.length} cases</CardTitle>
              <CardDescription>
                Written by {draft.model}. Edit the YAML below: delete cases you don&apos;t want, fix expectations, then save.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {draft.cases.map((c) => (
                <div key={c.id} className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="font-mono text-xs font-medium">{c.id}</span>
                  {c.tags.map((t) => (
                    <Badge key={t} variant={t.includes("advers") ? "destructive" : "outline"}>
                      {t}
                    </Badge>
                  ))}
                  <span className="truncate text-muted-foreground">{c.input}</span>
                </div>
              ))}
              {draft.dropped.length > 0 && (
                <div className="mt-2 rounded-lg border border-amber-300 p-2 text-xs text-amber-800 dark:text-amber-300">
                  <p className="font-medium">Dropped {draft.dropped.length} invalid draft(s):</p>
                  <ul className="list-disc pl-4">
                    {draft.dropped.map((d) => (
                      <li key={d}>{d}</li>
                    ))}
                  </ul>
                </div>
              )}
            </CardContent>
          </Card>
          <SuiteEditor key={draft.yaml} initialYaml={draft.yaml} saving={saving} onSave={save} />
        </div>
      )}
    </>
  );
}
