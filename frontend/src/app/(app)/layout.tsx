"use client";

import * as React from "react";
import { useRouter } from "next/navigation";
import { AppShell } from "@/components/shell/app-shell";
import { authApi } from "@/lib/api/domain";

export default function AppLayout({ children }: { children: React.ReactNode }) {
  const router = useRouter();
  const [ready, setReady] = React.useState(false);
  React.useEffect(() => {
    authApi.me().then(() => setReady(true)).catch(() => router.replace(`/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`));
  }, [router]);
  return ready ? <AppShell>{children}</AppShell> : <div className="min-h-dvh bg-canvas" aria-busy="true" />;
}
