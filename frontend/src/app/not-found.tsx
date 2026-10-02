import Link from "next/link";

import { Logo } from "@/components/brand/logo";
import { Button } from "@/components/ui/button";

export default function NotFound() {
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-6 px-6 text-center">
      <Logo />
      <div>
        <h1 className="text-heading text-ink">This page doesn’t exist</h1>
        <p className="mt-2 text-body text-ink2">The address may have changed, or the page was never part of SURAG.</p>
      </div>
      <Button asChild variant="primary">
        <Link href="/">Return to Overview</Link>
      </Button>
    </main>
  );
}
