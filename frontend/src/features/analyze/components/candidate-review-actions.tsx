"use client";

import * as React from "react";

import { Button } from "@/components/ui/button";
import type { CandidateRecord } from "@/lib/api/domain";

type Decision = "confirm" | "reject" | "needs_more_info";

export function CandidateReviewActions({ candidate, onReview }: {
  candidate: CandidateRecord;
  onReview: (candidate: CandidateRecord, decision: Decision, reason: string, changeType?: string) => Promise<boolean>;
}) {
  const [decision, setDecision] = React.useState<Decision | null>(null);
  const [changeType, setChangeType] = React.useState(candidate.change_type);
  const [reason, setReason] = React.useState("");
  const [saving, setSaving] = React.useState(false);
  const [error, setError] = React.useState("");

  const open = (next: Decision) => {
    setDecision(next);
    setChangeType(candidate.change_type);
    setReason("");
    setError("");
  };

  const submit = async () => {
    if (!decision || saving) return;
    const classChanged = changeType !== candidate.change_type;
    if (decision === "confirm" && changeType === "unknown") {
      setError("Choose an analyst class before confirming this unclassified change.");
      return;
    }
    if ((decision !== "confirm" || classChanged) && !reason.trim()) {
      setError("Add a reason so this review can be saved.");
      return;
    }
    setSaving(true);
    setError("");
    try {
      if (await onReview(candidate, decision, reason.trim(), classChanged ? changeType : undefined)) {
        setDecision(null);
        setReason("");
      } else {
        setError("Review was not saved. Check the notification and try again.");
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="mt-3 space-y-2">
      <div className="flex flex-wrap gap-2">
        <Button size="sm" onClick={() => open("confirm")} disabled={saving}>Confirm</Button>
        <Button size="sm" onClick={() => open("reject")} disabled={saving}>Reject</Button>
        <Button size="sm" onClick={() => open("needs_more_info")} disabled={saving}>Need more info</Button>
      </div>
      {decision && <div className="space-y-2 rounded-control border border-line-strong bg-well p-3">
        <p className="text-label text-ink">{decision === "confirm" ? "Confirm change" : decision === "reject" ? "Reject change" : "Request more information"}</p>
        {decision === "confirm" && <label className="block text-meta text-ink2">Analyst class
          <select className="mt-1 w-full rounded-control border border-line-strong bg-raised px-2 py-1 text-ink" value={changeType} onChange={(event) => setChangeType(event.target.value)}>
            {["unknown", "construction", "clearance", "water_variation", "road_development"].map((name) => <option key={name} value={name}>{name.replaceAll("_", " ")}</option>)}
          </select>
        </label>}
        <label className="block text-meta text-ink2">Reason {decision === "confirm" && changeType === candidate.change_type ? "(optional)" : "(required)"}
          <textarea className="mt-1 w-full rounded-control border border-line-strong bg-raised px-2 py-1 text-ink" rows={2} value={reason} onChange={(event) => setReason(event.target.value)} placeholder="Describe the evidence for this decision" />
        </label>
        {error && <p role="alert" className="text-meta text-danger">{error}</p>}
        <div className="flex gap-2"><Button size="sm" onClick={() => void submit()} disabled={saving} loading={saving}>Save review</Button><Button size="sm" onClick={() => setDecision(null)} disabled={saving}>Cancel</Button></div>
      </div>}
    </div>
  );
}
