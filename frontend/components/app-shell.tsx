"use client";

import {
  Activity,
  Bot,
  FileCode2,
  GitCompareArrows,
  LayoutDashboard,
  Loader2,
  Menu,
  Moon,
  Scale,
  ShieldAlert,
  Sparkles,
  Sun,
  Trophy,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useTheme } from "next-themes";
import { Suspense, useEffect, useState, useSyncExternalStore } from "react";

import { Button } from "@/components/ui/button";
import { api, serverStatus } from "@/lib/api";
import { cn } from "@/lib/utils";

const NAV = [
  { href: "/", label: "Dashboard", icon: LayoutDashboard },
  { href: "/agents", label: "Agents", icon: Bot },
  { href: "/suites", label: "Suites", icon: FileCode2 },
  { href: "/runs", label: "Runs", icon: Activity },
  { href: "/compare", label: "Compare", icon: GitCompareArrows },
  { href: "/leaderboard", label: "Leaderboard", icon: Trophy },
  { href: "/safety", label: "Safety report", icon: ShieldAlert },
  { href: "/calibration", label: "Judge calibration", icon: Scale },
  { href: "/generate", label: "Generate tests", icon: Sparkles },
] as const;

function isActive(pathname: string, href: string): boolean {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function ThemeToggle() {
  const { resolvedTheme, setTheme } = useTheme();
  const mounted = useSyncExternalStore(
    () => () => {},
    () => true,
    () => false,
  );
  const dark = mounted && resolvedTheme === "dark";
  return (
    <Button
      variant="ghost"
      size="icon"
      aria-label="Toggle dark mode"
      onClick={() => setTheme(dark ? "light" : "dark")}
    >
      {dark ? <Sun /> : <Moon />}
    </Button>
  );
}

/** Banner shown while Render's free server wakes up from sleep (~1 minute). */
function WakeBanner() {
  const waking = useSyncExternalStore(serverStatus.subscribe, serverStatus.isWaking, () => false);
  if (!waking) return null;
  return (
    <div className="flex items-center justify-center gap-2 border-b bg-amber-100 px-4 py-2 text-sm text-amber-900 dark:bg-amber-950 dark:text-amber-200">
      <Loader2 className="size-4 animate-spin" />
      Waking up the server (~1 min)… The free hosting plan sleeps when nobody uses it.
    </div>
  );
}

function NavLinks({ onNavigate }: { onNavigate?: () => void }) {
  // usePathname reads the URL; the fallback renders the same links without the highlight.
  return (
    <Suspense fallback={<NavList pathname="" onNavigate={onNavigate} />}>
      <ActiveNavList onNavigate={onNavigate} />
    </Suspense>
  );
}

function ActiveNavList({ onNavigate }: { onNavigate?: () => void }) {
  return <NavList pathname={usePathname()} onNavigate={onNavigate} />;
}

function NavList({ pathname, onNavigate }: { pathname: string; onNavigate?: () => void }) {
  return (
    <nav className="flex flex-col gap-1">
      {NAV.map(({ href, label, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          onClick={onNavigate}
          className={cn(
            "flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors",
            isActive(pathname, href)
              ? "bg-primary text-primary-foreground"
              : "text-muted-foreground hover:bg-muted hover:text-foreground",
          )}
        >
          <Icon className="size-4" />
          {label}
        </Link>
      ))}
    </nav>
  );
}

function Logo() {
  return (
    <Link href="/" className="flex items-center gap-2 font-semibold">
      <span className="flex size-7 items-center justify-center rounded-lg bg-primary text-primary-foreground">
        <Activity className="size-4" />
      </span>
      AgentProbe
    </Link>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const [menuOpen, setMenuOpen] = useState(false);

  // Ping the API once on load, so a sleeping server starts waking up immediately.
  useEffect(() => {
    api.health().catch(() => undefined);
  }, []);

  return (
    <div className="flex min-h-screen">
      <aside className="sticky top-0 hidden h-screen w-60 shrink-0 flex-col gap-6 border-r bg-card p-4 md:flex">
        <Logo />
        <NavLinks />
        <p className="mt-auto text-xs text-muted-foreground">Test and review AI agents.</p>
      </aside>

      {menuOpen && (
        <div className="fixed inset-0 z-50 flex md:hidden">
          <div className="flex w-64 flex-col gap-6 border-r bg-card p-4">
            <div className="flex items-center justify-between">
              <Logo />
              <Button variant="ghost" size="icon" aria-label="Close menu" onClick={() => setMenuOpen(false)}>
                <X />
              </Button>
            </div>
            <NavLinks onNavigate={() => setMenuOpen(false)} />
          </div>
          <button aria-label="Close menu" className="flex-1 bg-black/40" onClick={() => setMenuOpen(false)} />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <WakeBanner />
        <header className="flex h-14 items-center gap-2 border-b px-4">
          <Button variant="ghost" size="icon" className="md:hidden" aria-label="Open menu" onClick={() => setMenuOpen(true)}>
            <Menu />
          </Button>
          <div className="md:hidden">
            <Logo />
          </div>
          <div className="ml-auto">
            <ThemeToggle />
          </div>
        </header>
        <main className="mx-auto w-full max-w-7xl flex-1 p-4 md:p-8">{children}</main>
      </div>
    </div>
  );
}
