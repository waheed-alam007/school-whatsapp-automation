"use client";

import { useEffect, useState } from "react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, type StaffUser } from "@/lib/api";

export default function StaffHomePage() {
  const [user, setUser] = useState<StaffUser | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiGet<StaffUser>("/api/v1/auth/me")
      .then(setUser)
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Unable to load session");
      });
  }, []);

  return (
    <Card>
      <CardHeader>
        <CardTitle>Staff home</CardTitle>
        <CardDescription>
          {user
            ? `${user.full_name} is signed in as ${user.role} at ${user.school.name}.`
            : "Loading the current staff session."}
        </CardDescription>
      </CardHeader>
      <CardContent>
        {error ? <p className="text-sm text-red-600">{error}</p> : null}
        {user ? (
          <p className="text-sm text-muted-foreground">
            Signed in staff can use the layout shell. Admins can open Users.
          </p>
        ) : null}
      </CardContent>
    </Card>
  );
}
