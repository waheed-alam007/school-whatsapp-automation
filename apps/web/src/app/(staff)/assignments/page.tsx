"use client";

import { FormEvent, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { apiGet, apiSend, type StaffUser } from "@/lib/api";

type Assignment = {
  id: string;
  user_id: string;
  section_id: string;
  subject_id: string | null;
};

type AssignmentList = { items: Assignment[] };
type UserList = { items: StaffUser[] };
type Section = { id: string; academic_year: string; grade_label: string; name: string };
type SectionList = { items: Section[] };
type Subject = { id: string; name: string };
type SubjectList = { items: Subject[] };

export default function AssignmentsPage() {
  const [me, setMe] = useState<StaffUser | null>(null);
  const [ready, setReady] = useState(false);
  const [assignments, setAssignments] = useState<Assignment[]>([]);
  const [teachers, setTeachers] = useState<StaffUser[]>([]);
  const [sections, setSections] = useState<Section[]>([]);
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [userId, setUserId] = useState("");
  const [sectionId, setSectionId] = useState("");
  const [subjectId, setSubjectId] = useState("");

  async function load() {
    const current = await apiGet<StaffUser>("/api/v1/auth/me");
    setMe(current);
    if (current.role !== "admin") {
      return;
    }
    const [assignmentList, userList, sectionList, subjectList] = await Promise.all([
      apiGet<AssignmentList>("/api/v1/teacher-assignments"),
      apiGet<UserList>("/api/v1/users"),
      apiGet<SectionList>("/api/v1/sections"),
      apiGet<SubjectList>("/api/v1/subjects"),
    ]);
    setAssignments(assignmentList.items);
    setTeachers(userList.items.filter((user) => user.role === "teacher"));
    setSections(sectionList.items);
    setSubjects(subjectList.items);
  }

  useEffect(() => {
    load()
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : "Unable to load assignments");
      })
      .finally(() => setReady(true));
  }, []);

  async function onCreate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    try {
      await apiSend("/api/v1/teacher-assignments", "POST", {
        user_id: userId,
        section_id: sectionId,
        subject_id: subjectId || null,
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create assignment");
    }
  }

  async function onDelete(assignmentId: string) {
    setError(null);
    try {
      await apiSend(`/api/v1/teacher-assignments/${assignmentId}`, "DELETE");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to delete assignment");
    }
  }

  async function onCreateSubject(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    const name = String(data.get("name") || "");
    setError(null);
    try {
      await apiSend("/api/v1/subjects", "POST", { name });
      form.reset();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to create subject");
    }
  }

  if (!ready) {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Assignments</CardTitle>
          <CardDescription>Loading teacher assignments.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  if (!me || me.role !== "admin") {
    return (
      <Card>
        <CardHeader>
          <CardTitle>Assignments</CardTitle>
          <CardDescription>Only an admin can manage teacher assignments.</CardDescription>
        </CardHeader>
      </Card>
    );
  }

  return (
    <div className="space-y-6">
      <Card>
        <CardHeader>
          <CardTitle>Teacher assignments</CardTitle>
          <CardDescription>Assign teachers to sections and subjects.</CardDescription>
        </CardHeader>
        <CardContent className="space-y-3">
          {error ? <p className="text-sm text-red-600">{error}</p> : null}
          {assignments.map((assignment) => (
            <div key={assignment.id} className="flex items-center justify-between rounded-md border p-3">
              <p className="text-sm">
                {assignment.user_id} · {assignment.section_id}
                {assignment.subject_id ? ` · ${assignment.subject_id}` : " · class teacher"}
              </p>
              <Button type="button" variant="outline" onClick={() => onDelete(assignment.id)}>
                Remove
              </Button>
            </div>
          ))}
          <form className="grid gap-3 md:grid-cols-3" onSubmit={onCreate}>
            <select
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm"
              value={userId}
              onChange={(event) => setUserId(event.target.value)}
              required
            >
              <option value="">Teacher</option>
              {teachers.map((teacher) => (
                <option key={teacher.id} value={teacher.id}>
                  {teacher.full_name}
                </option>
              ))}
            </select>
            <select
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm"
              value={sectionId}
              onChange={(event) => setSectionId(event.target.value)}
              required
            >
              <option value="">Section</option>
              {sections.map((section) => (
                <option key={section.id} value={section.id}>
                  {section.grade_label} {section.name}
                </option>
              ))}
            </select>
            <select
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm"
              value={subjectId}
              onChange={(event) => setSubjectId(event.target.value)}
            >
              <option value="">Class teacher</option>
              {subjects.map((subject) => (
                <option key={subject.id} value={subject.id}>
                  {subject.name}
                </option>
              ))}
            </select>
            <Button type="submit">Create assignment</Button>
          </form>
        </CardContent>
      </Card>
      <Card>
        <CardHeader>
          <CardTitle>Subjects</CardTitle>
        </CardHeader>
        <CardContent>
          <form className="flex gap-3" onSubmit={onCreateSubject}>
            <input
              name="name"
              className="flex h-9 w-full rounded-md border border-input bg-transparent px-3 py-1 text-sm"
              placeholder="Subject name"
              required
            />
            <Button type="submit">Add subject</Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}
