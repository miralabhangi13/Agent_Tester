"use client";

import { FileCode2, Plus, Upload } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef } from "react";
import { toast } from "sonner";
import useSWR from "swr";

import { EmptyState, ErrorAlert, LoadingRows, PageHeader, errorMessage } from "@/components/common";
import { SeedButton } from "@/components/seed-button";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { api, type SuiteSummary } from "@/lib/api";
import { timeAgo } from "@/lib/format";

export default function SuitesPage() {
  const router = useRouter();
  const fileInput = useRef<HTMLInputElement>(null);
  const { data, error, isLoading } = useSWR<SuiteSummary[]>("/api/suites");

  async function upload(file: File | undefined) {
    if (!file) return;
    try {
      const suite = await api.uploadSuite(file);
      toast.success(`Uploaded "${suite.name}"`);
      router.push(`/suites/${suite.id}`);
    } catch (err) {
      toast.error(errorMessage(err));
    } finally {
      if (fileInput.current) fileInput.current.value = "";
    }
  }

  return (
    <>
      <PageHeader
        title="Suites"
        description="Test suites written in YAML: tasks, expected results and checks."
        actions={
          <>
            <input
              ref={fileInput}
              type="file"
              accept=".yaml,.yml"
              className="hidden"
              onChange={(e) => upload(e.target.files?.[0])}
            />
            <Button variant="outline" onClick={() => fileInput.current?.click()}>
              <Upload /> Upload YAML
            </Button>
            <Button asChild>
              <Link href="/suites/new">
                <Plus /> New suite
              </Link>
            </Button>
          </>
        }
      />
      {error && <ErrorAlert error={error} />}
      {isLoading ? (
        <LoadingRows />
      ) : !data?.length ? (
        <EmptyState icon={FileCode2} title="No suites yet" description="Write one, upload a .yaml file, or load the examples." action={<SeedButton />} />
      ) : (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {data.map((suite) => (
            <Link key={suite.id} href={`/suites/${suite.id}`}>
              <Card className="h-full transition-colors hover:bg-muted/50">
                <CardHeader>
                  <CardTitle>{suite.name}</CardTitle>
                  <CardDescription>{suite.description || "No description"}</CardDescription>
                </CardHeader>
                <CardContent className="text-xs text-muted-foreground">
                  {suite.case_count} cases · updated {timeAgo(suite.updated_at)}
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </>
  );
}
