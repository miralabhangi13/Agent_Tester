"use client";

import { Bot, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader, errorMessage } from "@/components/common";
import { RunDialog } from "@/components/run-dialog";
import { SeedButton } from "@/components/seed-button";
import { Badge } from "@/components/ui/badge";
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
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Textarea } from "@/components/ui/textarea";
import { api, type Agent } from "@/lib/api";
import { timeAgo } from "@/lib/format";

function parseHeaders(text: string): Record<string, string> {
  const headers: Record<string, string> = {};
  for (const line of text.split("\n")) {
    if (!line.trim()) continue;
    const at = line.indexOf(":");
    if (at <= 0) throw new Error(`Header must look like "Name: value", got "${line}"`);
    headers[line.slice(0, at).trim()] = line.slice(at + 1).trim();
  }
  return headers;
}

function NewAgentDialog({ onCreated }: { onCreated: () => void }) {
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [url, setUrl] = useState("");
  const [description, setDescription] = useState("");
  const [headers, setHeaders] = useState("");
  const [busy, setBusy] = useState(false);

  async function save(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    try {
      await api.createAgent({ name, url, description, headers: parseHeaders(headers) });
      toast.success(`Agent "${name}" added`);
      setOpen(false);
      setName("");
      setUrl("");
      setDescription("");
      setHeaders("");
      onCreated();
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button>
          <Plus /> New agent
        </Button>
      </DialogTrigger>
      <DialogContent>
        <form onSubmit={save} className="grid gap-4">
          <DialogHeader>
            <DialogTitle>Register an agent</DialogTitle>
            <DialogDescription>
              Any agent that accepts <code>POST {"{input, context}"}</code> and returns{" "}
              <code>{"{output, steps?, usage?}"}</code> can be tested.
            </DialogDescription>
          </DialogHeader>
          <div className="grid gap-2">
            <Label htmlFor="name">Name</Label>
            <Input id="name" value={name} onChange={(e) => setName(e.target.value)} placeholder="support-bot-v2" required />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="url">URL</Label>
            <Input
              id="url"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              placeholder="https://my-agent.example.com/run  or  demo:good-agent"
              required
            />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="description">Description</Label>
            <Input id="description" value={description} onChange={(e) => setDescription(e.target.value)} />
          </div>
          <div className="grid gap-2">
            <Label htmlFor="headers">HTTP headers (optional, one per line)</Label>
            <Textarea
              id="headers"
              value={headers}
              onChange={(e) => setHeaders(e.target.value)}
              placeholder="Authorization: Bearer ..."
              className="font-mono text-xs"
            />
            <p className="text-xs text-muted-foreground">Header values are stored on the server and never shown again.</p>
          </div>
          <DialogFooter>
            <Button type="submit" disabled={busy}>
              {busy ? "Saving…" : "Save agent"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}

export default function AgentsPage() {
  const { data, error, isLoading, mutate } = useSWR<Agent[]>("/api/agents");

  async function remove(agent: Agent) {
    if (!window.confirm(`Delete "${agent.name}" and all of its runs?`)) return;
    try {
      await api.deleteAgent(agent.id);
      toast.success(`Deleted "${agent.name}"`);
      await mutate();
    } catch (err) {
      toast.error(errorMessage(err));
    }
  }

  return (
    <>
      <PageHeader
        title="Agents"
        description="The agents you test. Use demo:<name> for the built-in demo agents."
        actions={<NewAgentDialog onCreated={() => mutate()} />}
      />
      {error && <ErrorAlert error={error} />}
      {isLoading ? (
        <LoadingRows />
      ) : !data?.length ? (
        <EmptyState
          icon={Bot}
          title="No agents yet"
          description="Register any HTTP agent, or load the three demo agents."
          action={<SeedButton />}
        />
      ) : (
        <div className="overflow-x-auto rounded-xl border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Name</TableHead>
                <TableHead>URL</TableHead>
                <TableHead>Description</TableHead>
                <TableHead>Added</TableHead>
                <TableHead className="text-right">Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {data.map((agent) => (
                <TableRow key={agent.id}>
                  <TableCell className="font-medium">{agent.name}</TableCell>
                  <TableCell>
                    <code className="text-xs">{agent.url}</code>
                    {agent.header_names.map((h) => (
                      <Badge key={h} variant="outline" className="ml-2">
                        {h}
                      </Badge>
                    ))}
                  </TableCell>
                  <TableCell className="max-w-sm truncate text-muted-foreground">{agent.description}</TableCell>
                  <TableCell className="text-muted-foreground">{timeAgo(agent.created_at)}</TableCell>
                  <TableCell className="text-right">
                    <div className="flex justify-end gap-1">
                      <RunDialog
                        agentId={agent.id}
                        trigger={
                          <Button variant="outline" size="sm">
                            <Play /> Run
                          </Button>
                        }
                      />
                      <Button variant="ghost" size="icon-sm" aria-label={`Delete ${agent.name}`} onClick={() => remove(agent)}>
                        <Trash2 />
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </>
  );
}
