"use client";

import * as React from "react";
import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { authApi } from "@/lib/api/domain";

export default function LoginPage() {
  const router = useRouter();
  const [initial, setInitial] = React.useState(false);
  const [email, setEmail] = React.useState("");
  const [password, setPassword] = React.useState("");
  const [error, setError] = React.useState("");
  const [busy, setBusy] = React.useState(false);

  React.useEffect(() => {
    authApi.setupRequired().then((result) => setInitial(result.setup_required)).catch(() => setError("Backend unavailable. Start the local services."));
  }, []);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await authApi.login(email, password, initial);
      const requested = new URLSearchParams(window.location.search).get("next");
      router.replace(requested?.startsWith("/") && !requested.startsWith("//") ? requested : "/");
      router.refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Sign in failed.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <main className="flex min-h-dvh items-center justify-center bg-canvas p-4">
      <form onSubmit={submit} className="w-full max-w-md space-y-5 rounded-panel border border-line-strong bg-surface p-7">
        <h1 className="text-title text-ink">{initial ? "Create local analyst account" : "Sign in to SURAG"}</h1>
        <p className="text-body text-ink2">{initial ? "Set up the first account for this offline installation." : "Open your projects and investigations."}</p>
        <label className="block text-label text-ink">Email<Input className="mt-2" type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
        <label className="block text-label text-ink">Password<Input className="mt-2" type="password" autoComplete={initial ? "new-password" : "current-password"} minLength={12} required value={password} onChange={(event) => setPassword(event.target.value)} /></label>
        {error && <p role="alert" className="text-body text-danger">{error}</p>}
        <Button type="submit" variant="primary" loading={busy} className="w-full">{initial ? "Create account" : "Sign in"}</Button>
      </form>
    </main>
  );
}
