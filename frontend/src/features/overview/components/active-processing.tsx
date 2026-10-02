import { ConfidenceMeter } from "@/components/data/confidence-meter";
import { Card } from "@/components/ui/card";
import { SectionHeader } from "@/components/ui/section-header";
import { StatusIndicator } from "@/components/ui/status-indicator";

import type { ProcessingJob } from "../types";
import { relativeTime } from "./investigation-status";

export function ActiveProcessing({ jobs }: { jobs: ProcessingJob[] }) {
  return (
    <section aria-labelledby="active-h" className="pb-8">
      <SectionHeader title="Active" level={2} className="mb-4 [&_h2]:text-subhead" />

      {jobs.length === 0 ? (
        <Card className="flex items-center gap-3 px-4 py-3.5">
          <StatusIndicator status="idle" label="Nothing processing right now" />
        </Card>
      ) : (
        <Card className="divide-y divide-line">
          {jobs.map((job) => (
            <div key={job.id} className="px-4 py-3.5">
              <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1">
                <div className="flex items-center gap-2.5">
                  <StatusIndicator status="live" label="Running" />
                  <span className="text-label text-ink">{job.name}</span>
                </div>
                <span className="text-micro text-ink3">Updated {relativeTime(job.updatedMinsAgo)}</span>
              </div>
              <p className="mb-3 mt-1 text-meta text-ink3">{job.stage}</p>
              <ConfidenceMeter label="Progress" value={job.progress} />
            </div>
          ))}
        </Card>
      )}
    </section>
  );
}
