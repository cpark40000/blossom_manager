export function apiBaseUrl(): string {
  if (process.env.NEXT_PUBLIC_API_URL) return process.env.NEXT_PUBLIC_API_URL;
  if (typeof window !== "undefined") return `${window.location.protocol}//${window.location.hostname}:8000`;
  return "http://127.0.0.1:8000";
}

export type Role = "ADMIN" | "OPERATOR" | "MEMBER";
export type MemberStatus = "ACTIVE" | "RESTING" | "INACTIVE" | "LEFT";
export type AttendanceStatus = "PRESENT" | "ABSENT" | "LATE" | "EXCUSED" | "UNKNOWN";

export type Member = {
  id: string;
  name: string;
  nickname: string | null;
  system_role: Role;
  status: MemberStatus;
  joined_at: string;
};

export function memberDisplayName(member: Pick<Member, "name" | "nickname">): string {
  return member.nickname ? `${member.name} (${member.nickname})` : member.name;
}

export type Event = {
  id: string;
  title: string;
  event_type: string;
  start_at: string;
  end_at: string;
  venue_id: string | null;
  venue_text: string | null;
  description: string | null;
  is_official_attendance: boolean;
  lesson_enabled: boolean;
  status: string;
  created_by: string;
};

export type AttendanceRecord = {
  id: string;
  event_id: string;
  member_id: string;
  status: AttendanceStatus;
  source?: "MANUAL" | "FACE_REVIEW";
  source_reference_id?: string | null;
  confirmed_by: string | null;
  confirmed_at: string | null;
};

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export function getToken(): string | null {
  return typeof window === "undefined" ? null : localStorage.getItem("blossom_access_token");
}

export function setToken(token: string): void {
  localStorage.setItem("blossom_access_token", token);
}

export function clearToken(): void {
  localStorage.removeItem("blossom_access_token");
}

export async function apiFetch<T>(path: string, options: RequestInit = {}): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData)) headers.set("Content-Type", "application/json");
  const response = await fetch(`${apiBaseUrl()}${path}`, { ...options, headers, cache: "no-store" });
  if (response.status === 401) clearToken();
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.detail ?? "요청을 처리하지 못했습니다.");
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export async function apiFetchBlob(path: string): Promise<Blob> {
  const token = getToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const response = await fetch(`${apiBaseUrl()}${path}`, { headers, cache: "no-store" });
  if (response.status === 401) clearToken();
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new ApiError(response.status, body?.detail ?? "사진을 불러오지 못했습니다.");
  }
  return response.blob();
}

export function formatEventDate(value: string): string {
  return new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul",
    month: "numeric",
    day: "numeric",
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

export function clubDateKey(value: Date): string {
  const parts = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(value);
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find(item => item.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

export function clubMonthKey(value: Date = new Date()): string {
  return clubDateKey(value).slice(0, 7);
}

export function clubDateTimeLocalValue(value: string): string {
  const parts = new Intl.DateTimeFormat("en", {
    timeZone: "Asia/Seoul",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(new Date(value));
  const part = (type: Intl.DateTimeFormatPartTypes) => parts.find(item => item.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}T${part("hour")}:${part("minute")}`;
}

export function clubDateTimeToIso(value: string): string {
  return new Date(`${value}:00+09:00`).toISOString();
}

export function clubMonthUtcRange(year: number, month: number): { from: string; to: string } {
  const nextYear = month === 12 ? year + 1 : year;
  const nextMonth = month === 12 ? 1 : month + 1;
  const monthText = String(month).padStart(2, "0");
  const nextMonthText = String(nextMonth).padStart(2, "0");
  return {
    from: new Date(`${year}-${monthText}-01T00:00:00+09:00`).toISOString(),
    to: new Date(`${nextYear}-${nextMonthText}-01T00:00:00+09:00`).toISOString(),
  };
}

export function isFutureEventDate(value: string): boolean {
  return clubDateKey(new Date(value)) > clubDateKey(new Date());
}
