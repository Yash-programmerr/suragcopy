import Link from "next/link";
import { Bookmark, Compass } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { EmptyState } from "@/components/ui/empty-state";

/** Explains what Saved is for and how to use it — never generic "no data" copy. */
export function SavedEmptyState() {
  return (
    <Card>
      <EmptyState
        visual={<Bookmark className="size-8" strokeWidth={1.25} />}
        title="Nothing saved yet"
        description="Save an investigation from the Investigations workspace to keep it here for quick access — whatever state it's in, from a draft to a completed one."
        action={
          <Button asChild variant="secondary">
            <Link href="/investigations">
              <Compass aria-hidden className="size-4" />
              Browse investigations
            </Link>
          </Button>
        }
      />
    </Card>
  );
}
