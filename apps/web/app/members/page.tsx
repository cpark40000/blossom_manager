"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, Member, Role } from "../lib/api";

type Position = "DIRECTOR" | "COACH" | "CAPTAIN" | "VICE_CAPTAIN" | "TREASURER";
type Assignment = { id: string; member_id: string; position: Position; started_at: string; ended_at: string | null };
const positionLabels: Record<Position, string> = { DIRECTOR: "감독", COACH: "코치", CAPTAIN: "주장", VICE_CAPTAIN: "부주장", TREASURER: "총무" };

export default function MembersPage() {
  const router = useRouter();
  const today = new Date().toISOString().slice(0, 10);
  const [members, setMembers] = useState<Member[]>([]);
  const [positions, setPositions] = useState<Assignment[]>([]);
  const [role, setRole] = useState<Role>("MEMBER");
  const [message, setMessage] = useState("");
  const [form, setForm] = useState({ name: "", nickname: "", login_id: "", temporary_password: "", joined_at: today });
  const [positionForm, setPositionForm] = useState<{ member_id: string; position: Position; started_at: string }>({ member_id: "", position: "CAPTAIN", started_at: `${new Date().getFullYear()}-01-01` });

  async function load() {
    try {
      const [loadedMembers, loadedPositions, session] = await Promise.all([apiFetch<Member[]>("/members"), apiFetch<Assignment[]>("/positions"), apiFetch<{ member: Member }>("/auth/me")]);
      setMembers(loadedMembers); setPositions(loadedPositions); setRole(session.member.system_role);
      setPositionForm(current => ({ ...current, member_id: current.member_id || loadedMembers[0]?.id || "" }));
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "회원 정보를 불러오지 못했습니다.");
    }
  }
  useEffect(() => { load(); }, []);
  const canManage = role === "ADMIN" || role === "OPERATOR";
  const activePosition = useMemo(() => positions.reduce<Record<string, Position>>((result, item) => {
    if ((!item.ended_at || item.ended_at >= today) && !result[item.member_id]) result[item.member_id] = item.position;
    return result;
  }, {}), [positions, today]);

  async function createMember(event: FormEvent) {
    event.preventDefault(); setMessage("");
    try {
      await apiFetch("/members", { method: "POST", body: JSON.stringify({ ...form, system_role: "MEMBER" }) });
      setForm({ name: "", nickname: "", login_id: "", temporary_password: "", joined_at: today });
      setMessage("회원 계정을 발급했습니다. 임시 비밀번호를 회원에게 안전하게 전달해주세요."); await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "회원 계정을 만들지 못했습니다."); }
  }

  async function assignPosition(event: FormEvent) {
    event.preventDefault(); setMessage("");
    try {
      await apiFetch(`/members/${positionForm.member_id}/positions`, { method: "POST", body: JSON.stringify({ position: positionForm.position, started_at: positionForm.started_at }) });
      setMessage(`${positionLabels[positionForm.position]} 직책을 반영했습니다.`); await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "직책을 변경하지 못했습니다."); }
  }

  async function changeRole(memberId: string, systemRole: Role) {
    try { await apiFetch(`/members/${memberId}`, { method: "PATCH", body: JSON.stringify({ system_role: systemRole }) }); await load(); }
    catch (cause) { setMessage(cause instanceof Error ? cause.message : "권한을 변경하지 못했습니다."); }
  }

  return <main><header><p>계정·직책</p><h1>회원 관리</h1></header>
    {message && <p className="notice">{message}</p>}
    {canManage && <details className="management-panel"><summary>새 회원 계정 발급</summary><form className="form" onSubmit={createMember}>
      <label>이름<input required value={form.name} onChange={e => setForm(current => ({ ...current, name: e.target.value }))} /></label>
      <label>닉네임<input required value={form.nickname} onChange={e => setForm(current => ({ ...current, nickname: e.target.value }))} /></label>
      <label>가입일<input type="date" required value={form.joined_at} onChange={e => setForm(current => ({ ...current, joined_at: e.target.value }))} /></label>
      <label>로그인 아이디<input minLength={3} required value={form.login_id} onChange={e => setForm(current => ({ ...current, login_id: e.target.value }))} /></label>
      <label>임시 비밀번호<input type="password" minLength={8} required value={form.temporary_password} onChange={e => setForm(current => ({ ...current, temporary_password: e.target.value }))} /></label>
      <button>계정 발급</button>
    </form></details>}
    {canManage && <details className="management-panel"><summary>운영진 직책 변경</summary><form className="form" onSubmit={assignPosition}>
      <label>회원<select value={positionForm.member_id} onChange={e => setPositionForm(current => ({ ...current, member_id: e.target.value }))}>{members.map(member => <option value={member.id} key={member.id}>{member.nickname}</option>)}</select></label>
      <label>직책<select value={positionForm.position} onChange={e => setPositionForm(current => ({ ...current, position: e.target.value as Position }))}>{Object.entries(positionLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
      <label>적용 시작일<input type="date" value={positionForm.started_at} onChange={e => setPositionForm(current => ({ ...current, started_at: e.target.value }))} /></label>
      <button disabled={!positionForm.member_id}>직책 저장</button>
    </form></details>}
    <section><h2>회원 {members.length}명</h2><div className="member-list">{members.map(member => <div key={member.id}><div><b>{member.nickname}</b><small>{member.name} · {activePosition[member.id] ? positionLabels[activePosition[member.id]] : "일반 회원"}</small></div>{role === "ADMIN" ? <select value={member.system_role} onChange={e => changeRole(member.id, e.target.value as Role)}><option value="MEMBER">회원</option><option value="OPERATOR">운영진</option><option value="ADMIN">관리자</option></select> : <span>{member.system_role === "OPERATOR" ? "운영진" : member.system_role === "ADMIN" ? "관리자" : "회원"}</span>}</div>)}</div></section>
    <BottomNav />
  </main>;
}
