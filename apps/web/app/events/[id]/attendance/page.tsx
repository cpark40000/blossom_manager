"use client";

import { useEffect, useMemo, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import Link from "next/link";
import { ApiError, apiFetch, AttendanceRecord, Event, formatEventDate, Member, memberDisplayName } from "../../../lib/api";

export default function ManualAttendancePage() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const [event, setEvent] = useState<Event | null>(null);
  const [members, setMembers] = useState<Member[]>([]);
  const [selected, setSelected] = useState<string[]>([]);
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
      setSelected(records.filter(record => record.status === "PRESENT").map(record => record.member_id));
    }).catch(reason => {
      if (reason instanceof ApiError && reason.status === 401) router.replace("/login");
      else setMessage(reason instanceof Error ? reason.message : "출석 정보를 불러오지 못했습니다.");
    });
  }, [id, router]);

  const visible = useMemo(() => members.filter(member => `${member.name} ${member.nickname ?? ""}`.toLowerCase().includes(search.toLowerCase())), [members, search]);

  function toggleAttendance(memberId: string) {
    setSelected(current => current.includes(memberId) ? current.filter(id => id !== memberId) : [...current, memberId]);
  }

  async function save() {
    setSaving(true); setMessage("");
    try {
      const records = members.map(member => ({ member_id: member.id, status: selected.includes(member.id) ? "PRESENT" : "ABSENT" }));
      await apiFetch(`/events/${id}/attendance`, { method: "PUT", body: JSON.stringify({ confirm: true, records }) });
      setMessage(`출석자 ${selected.length}명의 공식 출석을 확정했습니다.`);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "출석을 저장하지 못했습니다."); }
    finally { setSaving(false); }
  }

  if (!event) return <main><p>{message || "출석 정보를 불러오는 중…"}</p><Link href={`/events/${id}`}>돌아가기</Link></main>;
  return <main>
    <header><p>{formatEventDate(event.start_at)}</p><h1>수동 출석</h1></header>
    <section className="card"><strong>{event.title}</strong><p>참석한 회원의 이름만 눌러 선택한 뒤 출석을 확정해주세요.</p><b className="attendance-count">선택 {selected.length}명</b></section>
    <input className="search" placeholder="회원 이름 또는 닉네임 검색" value={search} onChange={e => setSearch(e.target.value)} />
    <div className="attendance-list">{visible.map(member => {
      const isSelected = selected.includes(member.id);
      return <button type="button" aria-pressed={isSelected} className={`attendance-person${isSelected ? " selected" : ""}`} onClick={() => toggleAttendance(member.id)} key={member.id}>
        <span className="attendance-check">{isSelected ? "✓" : ""}</span>
        <span><b>{memberDisplayName(member)}</b>{!member.nickname && <small>닉네임 미설정</small>}</span>
      </button>;
    })}</div>
    {message && <p className="notice">{message}</p>}
    <button className="full-button" onClick={save} disabled={saving || members.length === 0}>{saving ? "저장 중…" : `출석 확정 (${selected.length}명)`}</button>
    <Link className="secondary-button" href={`/events/${id}`}>일정 상세로</Link>
  </main>;
}
