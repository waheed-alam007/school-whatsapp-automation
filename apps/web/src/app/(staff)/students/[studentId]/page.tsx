"use client";

import { FormEvent, useEffect, useState } from "react";
import { useParams } from "next/navigation";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiGet, apiSend, type StaffUser } from "@/lib/api";

type Student = {
  id: string;
  admission_no: string;
  first_name: string;
  last_name: string;
  date_of_birth: string | null;
  gender: string | null;
  status: string;
};

type Guardian = {
  id: string;
  full_name: string;
  phone_e164: string;
  relationship: string;
  is_primary: boolean;
};

type GuardianList = {
  items: Guardian[];
};

export default function StudentDetailPage() {
  const params = useParams<{ studentId: string }>();
  const studentId = params.studentId;
  const [me, setMe] = useState<StaffUser | null>(null);
  const [student, setStudent] = useState<Student | null>(null);
  const [guardians, setGuardians] = useState<Guardian[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [guardianName, setGuardianName] = useState("");
  const [guardianPhone, setGuardianPhone] = useState("");
  const [relationship, setRelationship] = useState("mother");

  async function load() {
    const current = await apiGet<StaffUser>("/api/v1/auth/me");
    setMe(current);
    const detail = await apiGet<Student>(`/api/v1/students/${studentId}`);
    setStudent(detail);
    setFirstName(detail.first_name);
    setLastName(detail.last_name);
    const list = await apiGet<GuardianList>(`/api/v1/students/${studentId}/guardians`);
    setGuardians(list.items);
  }

  useEffect(() => {
    load().catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Unable to load student");
    });
    // Reload when the route student id changes.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [studentId]);

  async function onSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiSend(`/api/v1/students/${studentId}`, "PATCH", {
        first_name: firstName,
        last_name: lastName,
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to update student");
    }
  }

  async function onAddGuardian(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiSend(`/api/v1/students/${studentId}/guardians`, "POST", {
        full_name: guardianName,
        phone_e164: guardianPhone,
        relationship,
        is_primary: guardians.length === 0,
        whatsapp_consent: true,
      });
      setGuardianName("");
      setGuardianPhone("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to add guardian");
    }
  }

  const canWrite = me?.role === "admin";

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Student detail</CardTitle>
          <CardDescription>
            {student
              ? `${student.admission_no} · ${student.status}`
              : "Loading student record."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {error ? <p className="text-sm text-red-600">{error}</p> : null}
          {student && canWrite ? (
            <form className="grid gap-3 md:grid-cols-2" onSubmit={onSave}>
              <Input value={firstName} onChange={(event) => setFirstName(event.target.value)} />
              <Input value={lastName} onChange={(event) => setLastName(event.target.value)} />
              <Button type="submit">Save student</Button>
            </form>
          ) : null}
          {student && !canWrite ? (
            <p>
              {student.first_name} {student.last_name}
            </p>
          ) : null}
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Guardians</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {guardians.map((guardian) => (
            <div key={guardian.id} className="rounded-md border p-3">
              <p className="font-medium">{guardian.full_name}</p>
              <p className="text-sm text-muted-foreground">
                {guardian.relationship} · {guardian.phone_e164}
                {guardian.is_primary ? " · primary" : ""}
              </p>
            </div>
          ))}
          {canWrite ? (
            <form className="grid gap-3 md:grid-cols-3" onSubmit={onAddGuardian}>
              <Input
                placeholder="Guardian name"
                value={guardianName}
                onChange={(event) => setGuardianName(event.target.value)}
                required
              />
              <Input
                placeholder="Phone E.164"
                value={guardianPhone}
                onChange={(event) => setGuardianPhone(event.target.value)}
                required
              />
              <Input
                placeholder="Relationship"
                value={relationship}
                onChange={(event) => setRelationship(event.target.value)}
                required
              />
              <Button type="submit">Add guardian</Button>
            </form>
          ) : null}
        </CardContent>
      </Card>
    </div>
  );
}
