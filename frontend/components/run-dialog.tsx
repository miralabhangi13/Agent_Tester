"use client";

import { Play } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { errorMessage } from "@/components/common";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Switch } from "@/components/ui/switch";
import { api, type Agent, type Meta, type SuiteSummary } from "@/lib/api";

/** "Run a suite against an agent" dialog. Navigates to the live run page when started. */
export function RunDialog({
  agentId,
  suiteId,
  trigger,
}: {
  agentId?: number;
  suiteId?: number;
  trigger?: React.ReactNode;
}) {
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [agent, setAgent] = useState(agentId ? String(agentId) : "");
  const [suite, setSuite] = useState(suiteId ? String(suiteId) : "");
  const [judge, setJudge] = useState(true);
  const [busy, setBusy] = useState(false);

  const { data: agents } = useSWR<Agent[]>(open ? "/api/agents" : null);
  const { data: suites } = useSWR<SuiteSummary[]>(open ? "/api/suites" : null);
  const { data: meta } = useSWR<Meta>(open ? "/api/meta" : null);

  async function start() {
    setBusy(true);
    try {
      const run = await api.startRun({ agent_id: Number(agent), suite_id: Number(suite), judge });
      toast.success(`Run #${run.id} started`);
      setOpen(false);
      router.push(`/runs/${run.id}`);
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {trigger ?? (
          <Button>
            <Play /> New run
          </Button>
        )}
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Start a run</DialogTitle>
          <DialogDescription>Runs every case of the suite against the agent and scores the results.</DialogDescription>
        </DialogHeader>

        <div className="grid gap-4">
          <div className="grid gap-2">
            <Label>Agent</Label>
            <Select value={agent} onValueChange={setAgent}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Choose an agent" />
              </SelectTrigger>
              <SelectContent>
                {agents?.map((a) => (
                  <SelectItem key={a.id} value={String(a.id)}>
                    {a.name}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="grid gap-2">
            <Label>Suite</Label>
            <Select value={suite} onValueChange={setSuite}>
              <SelectTrigger className="w-full">
                <SelectValue placeholder="Choose a suite" />
              </SelectTrigger>
              <SelectContent>
                {suites?.map((s) => (
                  <SelectItem key={s.id} value={String(s.id)}>
                    {s.name} ({s.case_count} cases)
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex items-center justify-between rounded-lg border p-3">
            <div>
              <Label htmlFor="judge">LLM judge</Label>
              <p className="text-xs text-muted-foreground">
                {meta?.judge_configured
                  ? `Uses ${meta.judge} (free tier quota).`
                  : "No LLM configured on the server: judge checks will be skipped."}
              </p>
            </div>
            <Switch id="judge" checked={judge} onCheckedChange={setJudge} />
          </div>
        </div>

        <DialogFooter>
          <Button onClick={start} disabled={!agent || !suite || busy}>
            <Play /> {busy ? "Starting…" : "Start run"}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
