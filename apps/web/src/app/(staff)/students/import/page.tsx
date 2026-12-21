"use client";

import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, apiUpload, type StaffUser } from "@/lib/api";

type RejectedRow = {
  row: number;
  errors: string[];
};

type ImportReport = {
  accepted_count: number;
  rejected_count: number;
  rejected: RejectedRow[];
  dry_run: boolean;
};

export default function StudentImportPage() {
  const [me, setMe] = useState<StaffUser | null>(null);
  const [ready, setReady] = useState(false);
  const [file, setFile] = useState<File | null>(null);
  const [report, setReport] = useState<ImportReport | null>(null);
  const [committed, setCommitted] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiGet<StaffUser>("/api/v1/auth/me")
      .then(setMe)
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Unable to load session");
      })
      .finally(() => setReady(true));
  }, []);

  async function runImport(dryRun: boolean) {
    if (!file) {
      setError("Choose a .xlsx or .csv file first.");
      return;
    }
    setError(null);
    const form = new FormData();
    form.append("file", file);
    form.append("dry_run", dryRun ? "true" : "false");
    const path = dryRun ? "/api/v1/students/import?dry_run=true" : "/api/v1/students/import";
    const result = await apiUpload<ImportReport>(path, form);
    setReport(result);
    setCommitted(!dryRun);
  }

  async function onDryRun(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    try {
      await runImport(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to dry-run import");
    }
  }

  async function onCommit() {
    try {
      await runImport(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to commit import");
    }
  }

  if (!ready) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Import students</CardTitle>
          <CardDescription>Loading import access.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  if (!me || me.role !== "admin") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Import students</CardTitle>
          <CardDescription>Only an admin can import students.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Import students</CardTitle>
          <CardDescription>
            Upload Excel or CSV, review the dry-run report, then commit.
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <form className="space-y-3" onSubmit={onDryRun}>
            <input
              type="file"
              accept=".xlsx,.csv"
              onChange={(event) => {
                setFile(event.target.files?.[0] ?? null);
                setReport(null);
                setCommitted(false);
              }}
            />
            <Button type="submit">Run dry-run</Button>
          </form>
          {error ? <p className="text-sm text-red-600">{error}</p> : null}
        </CardContent>
      </Card>
      {report ? (
        <Card>
          <CardHeader>
            <CardTitle>{committed ? "Commit report" : "Dry-run report"}</CardTitle>
            <CardDescription>
              Accepted {report.accepted_count} · Rejected {report.rejected_count}
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-3">
            {report.rejected.map((row) => (
              <div key={row.row} className="rounded-md border p-3 text-sm">
                Row {row.row}: {row.errors.join(", ")}
              </div>
            ))}
            {!committed ? (
              <Button type="button" onClick={onCommit}>
                Confirm commit
              </Button>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
