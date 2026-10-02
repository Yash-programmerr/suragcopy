"use client";

import { ErrorState } from "@/components/ui/error-state";
import { Button } from "@/components/ui/button";
import { PageContainer } from "@/components/shell/page";

export default function RouteError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <PageContainer>
      <ErrorState
        title="This view failed to load"
        description="The rest of SURAG is unaffected. Try loading the view again."
        detail={error.digest ? `${error.message} (${error.digest})` : error.message}
        action={<Button onClick={reset}>Try again</Button>}
      />
    </PageContainer>
  );
}
