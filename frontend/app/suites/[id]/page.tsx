"use client";

import { Suspense } from "react";
import { Play, Trash2 } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { ErrorAlert, LoadingRows, PageHeader, errorMessage } from "@/components/common";
import { RunDialog } from "@/components/run-dialog";
import { RunsTable } from "@/components/runs-table";
import { SuiteEditor } from "@/components/suite-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { api, type Run, type SuiteDetail } from "@/lib/api";

function SuiteView() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const suite = useSWR<SuiteDetail>(`/api/suites/${id}`);
  const runs = useSWR<Run[]>(`/api/runs?suite_id=${id}&limit=20`);
  const [saving, setSaving] = useState(false);

  async function save(yaml: string) {
    setSaving(true);
    try {
      const updated = await api.updateSuite(Number(id), yaml);
      await suite.mutate(updated, { revalidate: false });
      toast.success("Suite saved");
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setSaving(false);
    }
  }

  async function remove() {
    if (!suite.data || !window.confirm(`Delete "${suite.data.name}" and all of its runs?`)) return;
    try {
      await api.deleteSuite(Number(id));
      toast.success("Suite deleted");
      router.push("/suites");
    } catch (error) {
      toast.error(errorMessage(error));
    }
  }

  if (suite.error) return <ErrorAlert error={suite.error} title="Could not load the suite" />;
  if (!suite.data) return <LoadingRows rows={8} />;

  return (
    <>
      <PageHeader
        title={suite.data.name}
        description={suite.data.description || `${suite.data.case_count} cases`}
        actions={
          <>
            <RunDialog
              suiteId={suite.data.id}
              trigger={
                <Button>
                  <Play /> Run this suite
                </Button>
              }
            />
            <Button variant="destructive" onClick={remove}>
              <Trash2 /> Delete
            </Button>
          </>
        }
      />
      <Tabs defaultValue="cases">
        <TabsList>
          <TabsTrigger value="cases">Cases ({suite.data.case_count})</TabsTrigger>
          <TabsTrigger value="yaml">Edit YAML</TabsTrigger>
          <TabsTrigger value="runs">Runs</TabsTrigger>
        </TabsList>

        <TabsContent value="cases" className="mt-4">
          <div className="overflow-x-auto rounded-xl border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Case</TableHead>
                  <TableHead>Input</TableHead>
                  <TableHead>Checks</TableHead>
                  <TableHead>Tags</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {suite.data.cases.map((c) => (
                  <TableRow key={c.id}>
                    <TableCell className="font-mono text-xs font-medium">{c.id}</TableCell>
                    <TableCell className="max-w-md whitespace-normal">{c.input}</TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {c.checks.map((check, i) => (
                          <Badge key={i} variant="secondary" className="font-mono">
                            {String(check.type)}
                          </Badge>
                        ))}
                      </div>
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-wrap gap-1">
                        {c.tags.map((tag) => (
                          <Badge key={tag} variant="outline">
                            {tag}
                          </Badge>
                        ))}
                      </div>
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </TabsContent>

        <TabsContent value="yaml" className="mt-4">
          <SuiteEditor key={suite.data.updated_at} initialYaml={suite.data.yaml} saving={saving} onSave={save} />
        </TabsContent>

        <TabsContent value="runs" className="mt-4">
          {runs.data?.length ? <RunsTable runs={runs.data} /> : <p className="text-sm text-muted-foreground">No runs yet.</p>}
        </TabsContent>
      </Tabs>
    </>
  );
}

export default function SuitePage() {
  // useParams reads the URL, which is only known at request time: Next.js needs a Suspense
  // boundary so it can prerender the fallback and stream this part in.
  return (
    <Suspense fallback={<LoadingRows rows={8} />}>
      <SuiteView />
    </Suspense>
  );
}
