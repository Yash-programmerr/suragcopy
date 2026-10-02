"use client";

import * as React from "react";
import { investigationApi } from "@/lib/api/domain";

/** Database-backed saved state, shared across devices for the same account. */
export function useSaved() {
  const [savedIds, setSavedIds] = React.useState<Set<string>>(() => new Set());

  React.useEffect(() => {
    investigationApi.list().then((rows) => setSavedIds(new Set(rows.filter((row) => row.saved).map((row) => row.id)))).catch(() => {});
  }, []);

  const toggleSaved = React.useCallback((id: string) => {
    const nextSaved = !savedIds.has(id);
    setSavedIds((prev) => {
      const next = new Set(prev);
      if (nextSaved) next.add(id); else next.delete(id);
      return next;
    });
    void investigationApi.save(id, nextSaved).catch(() => {
      setSavedIds((prev) => {
        const next = new Set(prev);
        if (nextSaved) next.delete(id); else next.add(id);
        return next;
      });
    });
  }, [savedIds]);

  return { savedIds, toggleSaved };
}
