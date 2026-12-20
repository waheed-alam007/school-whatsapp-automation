"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { ReactNode, useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { apiGet, apiSend, type StaffUser } from "@/lib/api";

export function StaffShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const [user, setUser] = useState<StaffUser | null>(null);

  useEffect(() => {
    apiGet<StaffUser>("/api/v1/auth/me")
      .then(setUser)
      .catch(() => {
        router.replace("/login");
      });
  }, [router]);

  async function logout() {
    await apiSend("/api/v1/auth/logout", "POST");
    router.replace("/login");
    router.refresh();
  }

  return (
    <div className="min-h-screen bg-muted/30">
      <header className="border-b bg-background">
        <div className="mx-auto flex max-w-5xl items-center justify-between px-6 py-4">
          <div>
            <p className="text-sm font-semibold">School Automation System</p>
            <p className="text-xs text-muted-foreground">
              {user ? `${user.full_name} · ${user.role}` : "Loading session"}
            </p>
          </div>
          <nav className="flex items-center gap-3">
            <Link
              href="/"
              className={`text-sm ${pathname === "/" ? "font-semibold" : "text-muted-foreground"}`}
            >
              Home
            </Link>
            <Link
              href="/students"
              className={`text-sm ${pathname.startsWith("/students") ? "font-semibold" : "text-muted-foreground"}`}
            >
              Students
            </Link>
            <Link
              href="/sections"
              className={`text-sm ${pathname === "/sections" ? "font-semibold" : "text-muted-foreground"}`}
            >
              Sections
            </Link>
            {user?.role === "admin" ? (
              <>
                <Link
                  href="/assignments"
                  className={`text-sm ${pathname === "/assignments" ? "font-semibold" : "text-muted-foreground"}`}
                >
                  Assignments
                </Link>
                <Link
                  href="/students/import"
                  className={`text-sm ${pathname === "/students/import" ? "font-semibold" : "text-muted-foreground"}`}
                >
                  Import
                </Link>
                <Link
                  href="/users"
                  className={`text-sm ${pathname === "/users" ? "font-semibold" : "text-muted-foreground"}`}
                >
                  Users
                </Link>
              </>
            ) : null}
            <Button type="button" variant="outline" onClick={logout}>
              Log out
            </Button>
          </nav>
        </div>
      </header>
      <main className="mx-auto max-w-5xl px-6 py-8">{children}</main>
    </div>
  );
}
