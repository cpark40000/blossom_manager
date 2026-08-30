"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ApiError, apiFetch, AttendanceRecord, AttendanceStatus, Event, formatEventDate, Member, memberDisplayName } from "../../../lib/api";

const statuses: [AttendanceStatus, string][] = [["PRESENT", "출석"], ["ABSENT", "결석"], ["LATE", "지각"], ["EXCUSED", "사유"]];

export default function ManualAttendancePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [event, setEvent] = useState<Event | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [selected, setSelected] = useState<Record<string, AttendanceStatus>>({});
  const [search, setSearch] = useState("");
  const [message, setMessage] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    Promise.all([
      apiFetch<Event>(`/events/${id}`), apiFetch<Member[]>("/members"),
      apiFetch<AttendanceRecord[]>(`/events/${id}/attendance`), apiFetch<{ member: Member }>("/auth/me"),
    ]).then(([loadedEvent, loadedMembers, records, session]) => {
      if (!(["ADMIN", "OPERATOR"] as string[]).includes(session.member.system_role)) {
        setMessage("관리자 또는 운영진만 출석을 확정할 수 있습니다."); return;
      }
      const eventDate = new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date(loadedEvent.start_at));
      setEvent(loadedEvent); setMembers(loadedMembers.filter(member => member.status === "ACTIVE" && member.joined_at <= eventDate));
      setSelected(Object.fromEntries(records.map(record => [record.member_id, record.status])));
    }).catch(reason => {
      if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
      else setMessage(reason instanceof Error ? reason.message : "출석 정보를 불러오지 못했습니다.");
    });
  }, [id, router]);

  const visible = useMemo(() => members.filter(member => `${member.name} ${member.nickname ?? ""}`.toLowerCase().includes(search.toLowerCase())), [members, search]);

  async function save(confirm: boolean) {
    setSaving(true); setMessage("");
    try {
      const records = members.map(member => ({ member_id: member.id, status: selected[member.id] ?? "UNKNOWN" }));
      await apiFetch(`/events/${id}/attendance`, { method: "PUT", body: JSON.stringify({ confirm, records }) });
      setMessage(confirm ? `${records.length}명의 공식 출석을 확정했습니다.` : "출석 상태를 임시 저장했습니다. 통계에는 확정 후 반영됩니다.");
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "출석을 저장하지 못했습니다."); }
    finally { setSaving(false); }
  }

  if (!event) return <main><p>{message || "출석 정보를 불러오는 중…"}</p><Link href={`/events/${id}`}>돌아가기</Link></main>;
  return <main>
    <header><p>{formatEventDate(event.start_at)}</p><h1>수동 출석</h1></header>
    <section className="card"><strong>{event.title}</strong><p>아래에서 확정한 기록만 공식 출석과 통계에 반영됩니다.</p></section>
    <input className="search" placeholder="회원 이름 또는 닉네임 검색" value={search} onChange={e => setSearch(e.target.value)} />
    <div className="attendance-list">{visible.map(member => <section className="attendance-row" key={member.id}>
      <div><b>{memberDisplayName(member)}</b>{!member.nickname && <small>닉네임 미설정</small>}</div>
      <div className="status-buttons">{statuses.map(([value, label]) => <button className={selected[member.id] === value ? "selected" : ""} onClick={() => setSelected(current => ({ ...current, [member.id]: value }))} key={value}>{label}</button>)}</div>
    </section>)}</div>
    {message && <p className="notice">{message}</p>}
    <div className="action-row"><button className="secondary-action" onClick={() => save(false)} disabled={saving || members.length === 0}>임시 저장</button><button className="full-button" onClick={() => save(true)} disabled={saving || members.length === 0}>{saving ? "저장 중…" : "공식 출석 확정"}</button></div>
    <Link className="secondary-button" href={`/events/${id}`}>일정 상세로</Link>
  </main>;
}
