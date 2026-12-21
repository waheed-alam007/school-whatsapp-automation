const API_BASE = "";

export type ApiError = {
  error: {
    code: string;
    message: string;
    request_id: string | null;
  };
};

export type School = {
  id: string;
  name: string;
  slug: string;
  timezone: string;
  status: string;
};

export type StaffUser = {
  id: string;
  email: string;
  full_name: string;
  role: "admin" | "teacher" | "accountant";
  is_active: boolean;
  staff_phone_e164: string | null;
  alert_on_admission: boolean;
  school: School;
};

function readCookie(name: string): string | null {
  if (typeof document === "undefined") {
    return null;
  }
  const prefix = `${name}=`;
  const match = document.cookie.split("; ").find((part) => part.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : null;
}

async function parseResponse<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let message = `Request failed: ${response.status}`;
    try {
      const body = (await response.json()) as ApiError;
      if (body.error?.message) {
        message = body.error.message;
      }
    } catch {
      // Keep the status message when the body is not JSON.
    }
    throw new Error(message);
  }
  if (response.status === 204) {
    return undefined as T;
  }
  return (await response.json()) as T;
}

export async function apiGet<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    credentials: "include",
  });
  return parseResponse<T>(response);
}

export async function apiSend<T>(
  path: string,
  method: "POST" | "PATCH" | "DELETE",
  body?: unknown,
): Promise<T> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  const csrf = readCookie("csrf_token");
  if (csrf) {
    headers["X-CSRF-Token"] = csrf;
  }
  const response = await fetch(`${API_BASE}${path}`, {
    method,
    credentials: "include",
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  return parseResponse<T>(response);
}

export async function apiUpload<T>(path: string, form: FormData): Promise<T> {
  const headers: Record<string, string> = {};
  const csrf = readCookie("csrf_token");
  if (csrf) {
    headers["X-CSRF-Token"] = csrf;
  }
  const response = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    credentials: "include",
    headers,
    body: form,
  });
  return parseResponse<T>(response);
}
