"use client";

import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { apiGet, apiSend, type StaffUser } from "@/lib/api";

type Section = {
  id: string;
  academic_year: string;
  grade_label: string;
  name: string;
};

type SectionList = { items: Section[] };
type Student = { id: string; first_name: string; last_name: string; admission_no: string };
type StudentList = { items: Student[] };

export default function SectionsPage() {
  const [me, setMe] = useState<StaffUser | null>(null);
  const [sections, setSections] = useState<Section[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [roster, setRoster] = useState<Student[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [year, setYear] = useState("2026");
  const [grade, setGrade] = useState("");
  const [name, setName] = useState("");
  const [studentId, setStudentId] = useState("");

  async function load() {
    const current = await apiGet<StaffUser>("/api/v1/auth/me");
    setMe(current);
    const list = await apiGet<SectionList>("/api/v1/sections");
    setSections(list.items);
  }

  useEffect(() => {
    load().catch((err: unknown) => {
      setError(err instanceof Error ? err.message : "Unable to load sections");
    });
  }, []);

  async function openRoster(sectionId: string) {
    setSelected(sectionId);
    setError(null);
    try {
      const list = await apiGet<StudentList>(`/api/v1/sections/${sectionId}/students`);
      setRoster(list.items);
    } catch (err) {
      setRoster([]);
      setError(err instanceof Error ? err.message : "Unable to load section students");
    }
  }

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiSend("/api/v1/sections", "POST", {
        academic_year: year,
        grade_label: grade,
        name,
      });
      setGrade("");
      setName("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create section");
    }
  }

  async function onEnroll(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selected) {
      return;
    }
    setError(null);
    try {
      await apiSend(`/api/v1/sections/${selected}/enrollments`, "POST", {
        student_id: studentId,
      });
      setStudentId("");
      await openRoster(selected);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to enroll student");
    }
  }

  const canWrite = me?.role === "admin";

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Sections</CardTitle>
          <CardDescription>Grade and section records for this school.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {error ? <p className="text-sm text-red-600">{error}</p> : null}
          {sections.map((section) => (
            <button
              key={section.id}
              type="button"
              className="block w-full rounded-md border p-3 text-left hover:bg-muted/40"
              onClick={() => openRoster(section.id)}
            >
              {section.academic_year} · Grade {section.grade_label} · {section.name}
            </button>
          ))}
        </CardContent>
      </Card>
      {canWrite ? (
        <Card>
          <CardHeader>
            <CardTitle>Add section</CardTitle>
          </CardHeader>
          <CardContent>
            <form className="grid gap-3 md:grid-cols-3" onSubmit={onCreate}>
              <Input value={year} onChange={(event) => setYear(event.target.value)} required />
              <Input
                placeholder="Grade"
                value={grade}
                onChange={(event) => setGrade(event.target.value)}
                required
              />
              <Input
                placeholder="Section name"
                value={name}
                onChange={(event) => setName(event.target.value)}
                required
              />
              <Button type="submit">Create section</Button>
            </form>
          </CardContent>
        </Card>
      ) : null}
      {selected ? (
        <Card>
          <CardHeader>
            <CardTitle>Section students</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {roster.map((student) => (
              <p key={student.id}>
                {student.first_name} {student.last_name} · {student.admission_no}
              </p>
            ))}
            {canWrite ? (
              <form className="flex gap-3" onSubmit={onEnroll}>
                <Input
                  placeholder="Student id"
                  value={studentId}
                  onChange={(event) => setStudentId(event.target.value)}
                  required
                />
                <Button type="submit">Enroll</Button>
              </form>
            ) : null}
          </CardContent>
        </Card>
      ) : null}
    </div>
  );
}
