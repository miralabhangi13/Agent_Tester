"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { toast } from "sonner";

import { PageHeader, errorMessage } from "@/components/common";
import { SUITE_TEMPLATE, SuiteEditor } from "@/components/suite-editor";
import { api } from "@/lib/api";

export default function NewSuitePage() {
  const router = useRouter();
  const [saving, setSaving] = useState(false);

  async function save(yaml: string) {
    setSaving(true);
    try {
      const suite = await api.createSuite(yaml);
      toast.success(`Created "${suite.name}"`);
      router.push(`/suites/${suite.id}`);
    } catch (error) {
      toast.error(errorMessage(error));
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader title="New suite" description="Edit the template. It is validated while you type." />
      <SuiteEditor initialYaml={SUITE_TEMPLATE} saving={saving} onSave={save} />
    </>
  );
}
