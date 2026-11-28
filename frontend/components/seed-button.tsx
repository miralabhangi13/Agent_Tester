"use client";

import { Sparkles } from "lucide-react";
import { useState } from "react";
import { toast } from "sonner";
import { useSWRConfig } from "swr";

import { errorMessage } from "@/components/common";
import { Button } from "@/components/ui/button";
import { api } from "@/lib/api";

/** One click: add the 3 demo agents and the 3 example suites (safe to click twice). */
export function SeedButton({ variant = "default" }: { variant?: "default" | "outline" }) {
  const { mutate } = useSWRConfig();
  const [busy, setBusy] = useState(false);

  async function seed() {
    setBusy(true);
    try {
      const result = await api.seedDemo();
      const added = result.agents_created.length + result.suites_created.length;
      toast.success(added ? `Added ${result.agents_created.length} agents and ${result.suites_created.length} suites` : "Demo data is already loaded");
      await mutate((key) => typeof key === "string" && key.startsWith("/api/"));
    } catch (error) {
      toast.error(errorMessage(error));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Button variant={variant} onClick={seed} disabled={busy}>
      <Sparkles /> {busy ? "Loading…" : "Load demo agents & suites"}
    </Button>
  );
}
