"use client";

import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiGet, apiSend, type StaffUser } from "@/lib/api";

type UserList = {
  items: StaffUser[];
};

export default function UsersPage() {
  const [me, setMe] = useState<StaffUser | null>(null);
  const [ready, setReady] = useState(false);
  const [users, setUsers] = useState<StaffUser[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [role, setRole] = useState("teacher");
  const [phone, setPhone] = useState("");
  const [alertOnAdmission, setAlertOnAdmission] = useState(false);

  async function load() {
    const current = await apiGet<StaffUser>("/api/v1/auth/me");
    setMe(current);
    if (current.role !== "admin") {
      return;
    }
    const list = await apiGet<UserList>("/api/v1/users");
    setUsers(list.items);
  }

  useEffect(() => {
    load()
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Unable to load users");
      })
      .finally(() => {
        setReady(true);
      });
  }, []);

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiSend("/api/v1/users", "POST", {
        email,
        password,
        full_name: fullName,
        role,
        staff_phone_e164: phone || null,
        alert_on_admission: alertOnAdmission,
      });
      setEmail("");
      setPassword("");
      setFullName("");
      setPhone("");
      setAlertOnAdmission(false);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create user");
    }
  }

  async function onToggleAlert(user: StaffUser) {
    setError(null);
    try {
      await apiSend(`/api/v1/users/${user.id}`, "PATCH", {
        staff_phone_e164: user.staff_phone_e164,
        alert_on_admission: !user.alert_on_admission,
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update user");
    }
  }

  if (!ready) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Users</CardTitle>
          <CardDescription>Loading staff access.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  if (!me || me.role !== "admin") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Users</CardTitle>
          <CardDescription>Only an admin can manage staff users.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Users</CardTitle>
          <CardDescription>Create staff accounts and set admission-alert details.</CardDescription>
        </CardHeader>
        <CardContent>
          <form className="grid gap-3 md:grid-cols-2" onSubmit={onCreate}>
            <Input
              placeholder="Full name"
              value={fullName}
              onChange={(event) => setFullName(event.target.value)}
              required
            />
            <Input
              placeholder="Email"
              type="email"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
            <Input
              placeholder="Password"
              type="password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              required
            />
            <select
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm"
              value={role}
              onChange={(event) => setRole(event.target.value)}
            >
              <option value="admin">admin</option>
              <option value="teacher">teacher</option>
              <option value="accountant">accountant</option>
            </select>
            <Input
              placeholder="Staff phone E.164"
              value={phone}
              onChange={(event) => setPhone(event.target.value)}
            />
            <label className="flex items-center gap-2 text-sm">
              <input
                type="checkbox"
                checked={alertOnAdmission}
                onChange={(event) => setAlertOnAdmission(event.target.checked)}
              />
              Alert on admission
            </label>
            <Button type="submit">Create user</Button>
          </form>
          {error ? <p className="mt-3 text-sm text-red-600">{error}</p> : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Current staff</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {users.map((user) => (
            <div key={user.id} className="flex items-center justify-between rounded-md border p-3">
              <div>
                <p className="font-medium">{user.full_name}</p>
                <p className="text-sm text-muted-foreground">
                  {user.email} · {user.role}
                  {user.staff_phone_e164 ? ` · ${user.staff_phone_e164}` : ""}
                  {user.alert_on_admission ? " · admission alerts on" : ""}
                </p>
              </div>
              <Button type="button" variant="outline" onClick={() => onToggleAlert(user)}>
                {user.alert_on_admission ? "Disable alerts" : "Enable alerts"}
              </Button>
            </div>
          ))}
        </CardContent>
      </Card>
    </div>
  );
}
