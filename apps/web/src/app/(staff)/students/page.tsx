"use client";

import Link from "next/link";
import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiGet, apiSend, type StaffUser } from "@/lib/api";

type Student = {
  id: string;
  admission_no: string;
  first_name: string;
  last_name: string;
  status: string;
};

type StudentList = {
  items: Student[];
};

export default function StudentsPage() {
  const [me, setMe] = useState<StaffUser | null>(null);
  const [students, setStudents] = useState<Student[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [admissionNo, setAdmissionNo] = useState("");
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");

  async function load() {
    const current = await apiGet<StaffUser>("/api/v1/auth/me");
    setMe(current);
    const list = await apiGet<StudentList>("/api/v1/students");
    setStudents(list.items);
  }

  useEffect(() => {
    load().catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Unable to load students");
    });
  }, []);

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiSend("/api/v1/students", "POST", {
        admission_no: admissionNo,
        first_name: firstName,
        last_name: lastName,
      });
      setAdmissionNo("");
      setFirstName("");
      setLastName("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create student");
    }
  }

  const canWrite = me?.role === "admin";

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Students</CardTitle>
          <CardDescription>
            {me?.role === "teacher"
              ? "Students in your assigned sections."
              : "Student records for this school."}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {error ? <p className="text-sm text-red-600">{error}</p> : null}
          {students.map((student) => (
            <Link
              key={student.id}
              href={`/students/${student.id}`}
              className="block rounded-md border p-3 hover:bg-muted/40"
            >
              <p className="font-medium">
                {student.first_name} {student.last_name}
              </p>
              <p className="text-sm text-muted-foreground">
                {student.admission_no} · {student.status}
              </p>
            </Link>
          ))}
          {students.length === 0 ? (
            <p className="text-sm text-muted-foreground">No students to show.</p>
          ) : null}
        </CardContent>
      </Card>
      {canWrite ? (
        <Card>
          <CardHeader>
            <CardTitle>Add student</CardTitle>
          </CardHeader>
          <CardContent>
            <form className="grid gap-3 md:grid-cols-3" onSubmit={onCreate}>
              <Input
                placeholder="Admission number"
                value={admissionNo}
                onChange={(event) => setAdmissionNo(event.target.value)}
                required
              />
              <Input
                placeholder="First name"
                value={firstName}
                onChange={(event) => setFirstName(event.target.value)}
                required
              />
              <Input
                placeholder="Last name"
                value={lastName}
                onChange={(event) => setLastName(event.target.value)}
                required
              />
              <Button type="submit">Create student</Button>
            </form>
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
