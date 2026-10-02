"use client";

import * as React from "react";
import { RefreshCw } from "lucide-react";

import { Readout } from "@/components/data/readout";
import { PageContainer, PageHeader } from "@/components/shell/page";
import { Button } from "@/components/ui/button";
import { Card } from "@/components/ui/card";
import { ErrorState } from "@/components/ui/error-state";
import { Field } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { StatusIndicator } from "@/components/ui/status-indicator";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { env } from "@/lib/config/env";
import { useBackendHealth } from "@/lib/hooks/use-backend-health";

export default function SettingsPage() {
  const { state, refresh } = useBackendHealth(60_000);
  const [checking, setChecking] = React.useState(false);
  const [coordFormat, setCoordFormat] = React.useState("dd");
  const [units, setUnits] = React.useState("metric");

  const recheck = async () => {
    setChecking(true);
    await refresh();
    setChecking(false);
  };

  return (
    <PageContainer>
      <PageHeader title="Settings" description="Preferences and the status of the services SURAG depends on." />

      <Tabs defaultValue="connection">
        <TabsList className="px-0">
          <TabsTrigger value="connection">Connection</TabsTrigger>
          <TabsTrigger value="preferences">Preferences</TabsTrigger>
        </TabsList>

        <TabsContent value="connection" className="pt-6">
          <Card className="max-w-2xl">
            <div className="flex items-center justify-between gap-4 border-b border-line px-5 py-4">
              <div>
                <h2 className="text-subhead text-ink">Backend API</h2>
                <p className="coord mt-1 break-all">{env.apiBaseUrl}</p>
              </div>
              <Button onClick={recheck} loading={checking} leadingIcon={<RefreshCw className="size-3.5" />}>
                Check again
              </Button>
            </div>

            <div className="p-5">
              {state.status === "loading" && (
                <div className="grid grid-cols-2 gap-5 sm:grid-cols-4" aria-busy>
                  {[0, 1, 2, 3].map((i) => (
                    <div key={i} className="space-y-2">
                      <Skeleton className="h-3 w-16" />
                      <Skeleton className="h-5 w-24" />
                    </div>
                  ))}
                </div>
              )}
              {state.status === "success" && (
                <>
                  <StatusIndicator status="live" label="Connected" className="mb-5 text-body text-ink" />
                  <dl className="grid grid-cols-2 gap-x-6 gap-y-5 sm:grid-cols-4">
                    <Readout label="Status" value={state.data.status} size="sm" />
                    <Readout label="Service" value={state.data.service} size="sm" />
                    <Readout label="Environment" value={state.data.environment} size="sm" />
                    <Readout label="Version" value={state.data.version} size="sm" mono />
                  </dl>
                  <p className="mt-5 text-meta text-ink3">Last checked {state.checkedAt.toISOString().slice(11, 19)} UTC</p>
                </>
              )}
              {state.status === "error" && (
                <ErrorState
                  title="Can’t reach the backend"
                  description="Start the FastAPI server, or set NEXT_PUBLIC_API_BASE_URL to its address, then check again."
                  detail={state.message}
                />
              )}
            </div>
          </Card>
        </TabsContent>

        <TabsContent value="preferences" className="pt-6">
          <Card className="max-w-2xl p-5">
            <div className="grid gap-5 sm:grid-cols-2">
              <Field label="Coordinate format" htmlFor="coord-format" hint="How positions are displayed on the map.">
                <Select
                  id="coord-format"
                  value={coordFormat}
                  onValueChange={setCoordFormat}
                  options={[{ value: "dd", label: "Decimal degrees" }, { value: "dms", label: "Degrees, minutes, seconds" }]}
                />
              </Field>
              <Field label="Distance units" htmlFor="units" hint="Used by measurements and scale bars.">
                <Select
                  id="units"
                  value={units}
                  onValueChange={setUnits}
                  options={[{ value: "metric", label: "Metric (km)" }, { value: "imperial", label: "Imperial (mi)" }]}
                />
              </Field>
            </div>
            <p className="mt-6 text-meta text-ink3">Preferences are not saved yet. Persistence arrives with user accounts in a later phase.</p>
          </Card>
        </TabsContent>
      </Tabs>
    </PageContainer>
  );
}
