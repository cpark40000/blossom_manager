"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, Member, memberDisplayName, MemberStatus, Role } from "../lib/api";

type Position = "PRESIDENT" | "DIRECTOR" | "COACH" | "CAPTAIN" | "VICE_CAPTAIN" | "TREASURER";
type DutyType = "VEST" | "WATER";
type Assignment = { id: string; member_id: string; position: Position; started_at: string; ended_at: string | null };
const positionLabels: Record<Position, string> = { PRESIDENT: "회장", DIRECTOR: "감독", COACH: "코치", CAPTAIN: "주장", VICE_CAPTAIN: "부주장", TREASURER: "총무" };
const dutyLabels: Record<DutyType, string> = { VEST: "조끼", WATER: "물" };

export default function MembersPage() {
  const router = useRouter();
  const today = new Date().toISOString().slice(0, 10);
  const [members, setMembers] = useState<Member[]>([]);
  const [positions, setPositions] = useState<Assignment[]>([]);
  const [role, setRole] = useState<Role>("MEMBER");
  const [me, setMe] = useState<Member | null>(null);
  const [message, setMessage] = useState("");
  const [form, setForm] = useState({ name: "", login_id: "" });
  const [nickname, setNickname] = useState("");
  const [nicknameAvailable, setNicknameAvailable] = useState<boolean | null>(null);
  const [positionForm, setPositionForm] = useState<{ member_id: string; position: Position; started_at: string }>({ member_id: "", position: "CAPTAIN", started_at: `${new Date().getFullYear()}-01-01` });
  const [defaultDuties, setDefaultDuties] = useState<Record<DutyType, string[]>>({ VEST: [], WATER: [] });

  async function load() {
    try {
      const [loadedMembers, loadedPositions, session, vestDefaults, waterDefaults] = await Promise.all([
        apiFetch<Member[]>("/members"),
        apiFetch<Assignment[]>("/positions"),
        apiFetch<{ member: Member }>("/auth/me"),
        apiFetch<{ member_ids: string[] }>("/duties/defaults/VEST"),
        apiFetch<{ member_ids: string[] }>("/duties/defaults/WATER"),
      ]);
      setMembers(loadedMembers); setPositions(loadedPositions); setRole(session.member.system_role); setMe(session.member);
      setDefaultDuties({ VEST: vestDefaults.member_ids, WATER: waterDefaults.member_ids });
      setNickname(current => current || session.member.nickname || "");
      setPositionForm(current => ({ ...current, member_id: current.member_id || loadedMembers[0]?.id || "" }));
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "회원 정보를 불러오지 못했습니다.");
    }
  }
  useEffect(() => { load(); }, []);
  const canManage = role === "ADMIN" || role === "OPERATOR";
  const currentMembers = useMemo(() => members.filter(member => member.status !== "LEFT"), [members]);
  const withdrawnMembers = useMemo(() => members.filter(member => member.status === "LEFT"), [members]);
  const activePosition = useMemo(() => positions.reduce<Record<string, Position>>((result, item) => {
    if ((!item.ended_at || item.ended_at >= today) && !result[item.member_id]) result[item.member_id] = item.position;
    return result;
  }, {}), [positions, today]);

  async function createMember(event: FormEvent) {
    event.preventDefault(); setMessage("");
    try {
      await apiFetch("/members", { method: "POST", body: JSON.stringify({ ...form, system_role: "MEMBER" }) });
      setForm({ name: "", login_id: "" });
      setMessage(form.login_id ? "회원 계정을 발급했습니다. 초기 비밀번호는 1234입니다." : "전화번호 없이 회원을 등록했습니다. 계정은 전화번호 등록 후 발급할 수 있습니다."); await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "회원 계정을 만들지 못했습니다."); }
  }

  async function checkNickname() {
    const normalized = nickname.trim();
    if (!normalized) { setMessage("사용할 닉네임을 입력해주세요."); setNicknameAvailable(null); return; }
    try {
      const result = await apiFetch<{ available: boolean }>(`/members/nickname-availability?nickname=${encodeURIComponent(normalized)}&exclude_member_id=${me?.id ?? ""}`);
      setNicknameAvailable(result.available);
      setMessage(result.available ? "사용할 수 있는 닉네임입니다." : "이미 사용 중인 닉네임입니다.");
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "닉네임 중복 여부를 확인하지 못했습니다."); }
  }

  async function saveNickname(event: FormEvent) {
    event.preventDefault();
    if (!me || nicknameAvailable !== true) { setMessage("닉네임 중복 확인을 먼저 해주세요."); return; }
    try {
      const updated = await apiFetch<Member>(`/members/${me.id}`, { method: "PATCH", body: JSON.stringify({ nickname: nickname.trim() }) });
      setMe(updated); setNickname(updated.nickname ?? ""); setNicknameAvailable(null);
      setMessage("닉네임을 저장했습니다."); await load();
    } catch (cause) { setNicknameAvailable(null); setMessage(cause instanceof Error ? cause.message : "닉네임을 저장하지 못했습니다."); }
  }

  async function assignPosition(event: FormEvent) {
    event.preventDefault(); setMessage("");
    try {
      await apiFetch(`/members/${positionForm.member_id}/positions`, { method: "POST", body: JSON.stringify({ position: positionForm.position, started_at: positionForm.started_at }) });
      setMessage(`${positionLabels[positionForm.position]} 직책을 반영했습니다.`); await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "직책을 변경하지 못했습니다."); }
  }

  async function changeRole(memberId: string, systemRole: Role) {
    setMessage("");
    try { await apiFetch(`/members/${memberId}`, { method: "PATCH", body: JSON.stringify({ system_role: systemRole }) }); await load(); }
    catch (cause) { setMessage(cause instanceof Error ? cause.message : "권한을 변경하지 못했습니다."); }
  }

  async function changeStatus(memberId: string, status: MemberStatus) {
    setMessage("");
    try {
      await apiFetch(`/members/${memberId}`, { method: "PATCH", body: JSON.stringify({ status }) });
      await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "회원 상태를 변경하지 못했습니다."); }
  }

  async function withdrawMember(member: Member) {
    if (!window.confirm(`${memberDisplayName(member)} 회원을 탈퇴 처리할까요?\n기존 출석과 당번 기록은 유지됩니다.`)) return;
    await changeStatus(member.id, "LEFT");
  }

  async function saveDefaultDuty(dutyType: DutyType) {
    try {
      await apiFetch(`/duties/defaults/${dutyType}`, { method: "PUT", body: JSON.stringify({ member_ids: defaultDuties[dutyType] }) });
      setMessage(`새 일정의 기본 ${dutyLabels[dutyType]} 당번을 저장했습니다.`);
      await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "기본 당번을 저장하지 못했습니다."); }
  }

  return <main><header><p>계정·직책</p><h1>회원 관리</h1></header>
    {message && <p className="notice">{message}</p>}
    <details className="management-panel" open={!me?.nickname}><summary>내 닉네임 설정</summary><form className="form" onSubmit={saveNickname}>
      <p className="muted">활동 내역에는 이름(닉네임)으로 표시됩니다. 닉네임은 다른 회원과 중복될 수 없습니다.</p>
      <label>닉네임<input maxLength={100} value={nickname} onChange={e => { setNickname(e.target.value); setNicknameAvailable(null); }} /></label>
      <div className="action-row"><button type="button" className="secondary-action" onClick={checkNickname}>중복 확인</button><button disabled={nicknameAvailable !== true}>닉네임 저장</button></div>
      <Link className="secondary-button" href="/change-password">비밀번호 변경</Link>
    </form></details>
    {canManage && <details className="management-panel"><summary>새 회원 계정 발급</summary><form className="form" onSubmit={createMember}>
      <label>이름<input required value={form.name} onChange={e => setForm(current => ({ ...current, name: e.target.value }))} /></label>
      <label>휴대폰 번호 (선택)<input type="tel" inputMode="numeric" autoComplete="tel" placeholder="나중에 입력 가능" value={form.login_id} onChange={e => setForm(current => ({ ...current, login_id: e.target.value }))} /></label>
      <p className="muted">전화번호가 없어도 회원 명단에 먼저 등록할 수 있습니다. 전화번호를 입력하면 로그인 아이디로 사용되며 초기 비밀번호는 1234입니다.</p>
      <button>회원 등록</button>
    </form></details>}
    {canManage && <details className="management-panel"><summary>운영진 직책 변경</summary><form className="form" onSubmit={assignPosition}>
      <label>회원<select value={positionForm.member_id} onChange={e => setPositionForm(current => ({ ...current, member_id: e.target.value }))}>{members.map(member => <option value={member.id} key={member.id}>{memberDisplayName(member)}</option>)}</select></label>
      <label>직책<select value={positionForm.position} onChange={e => setPositionForm(current => ({ ...current, position: e.target.value as Position }))}>{Object.entries(positionLabels).map(([value, label]) => <option value={value} key={value}>{label}</option>)}</select></label>
      <label>적용 시작일<input type="date" value={positionForm.started_at} onChange={e => setPositionForm(current => ({ ...current, started_at: e.target.value }))} /></label>
      <button disabled={!positionForm.member_id}>직책 저장</button>
    </form></details>}
    {canManage && <details className="management-panel"><summary>기본 당번 관리</summary>
      <p className="muted">새 일정을 만들 때 선택된 회원이 해당 당번으로 자동 배정됩니다.</p>
      {(["VEST", "WATER"] as DutyType[]).map(dutyType => <div className="duty-card" key={dutyType}>
        <h3>{dutyLabels[dutyType]} 당번</h3>
        <div className="member-checks">{members.filter(member => member.status === "ACTIVE").map(member => <label key={member.id}>
          <input type="checkbox" checked={defaultDuties[dutyType].includes(member.id)} onChange={event => setDefaultDuties(current => ({ ...current, [dutyType]: event.target.checked ? [...current[dutyType], member.id] : current[dutyType].filter(id => id !== member.id) }))} />
          {memberDisplayName(member)}
        </label>)}</div>
        <button className="small-button" type="button" onClick={() => saveDefaultDuty(dutyType)}>기본 배정 저장</button>
      </div>)}
    </details>}
    <section><h2>회원 {currentMembers.length}명</h2><div className="member-list">{currentMembers.map(member => {
      const canWithdraw = member.id !== me?.id && (role === "ADMIN" || member.system_role !== "ADMIN");
      return <div className={member.status === "RESTING" ? "resting" : ""} key={member.id}><div><b>{memberDisplayName(member)}</b><small>{member.status === "RESTING" ? "휴식 중 · " : ""}{member.nickname ? "" : "닉네임 미설정 · "}{activePosition[member.id] ? positionLabels[activePosition[member.id]] : "일반 회원"}</small></div><div className="member-actions">{role === "ADMIN" ? <select value={member.system_role} onChange={e => changeRole(member.id, e.target.value as Role)}><option value="MEMBER">회원</option><option value="OPERATOR">운영진</option><option value="ADMIN">관리자</option></select> : <span>{member.system_role === "OPERATOR" ? "운영진" : member.system_role === "ADMIN" ? "관리자" : "회원"}</span>}{canManage && <label className="rest-toggle"><input type="checkbox" checked={member.status === "RESTING"} disabled={role !== "ADMIN" && member.system_role === "ADMIN"} onChange={event => changeStatus(member.id, event.target.checked ? "RESTING" : "ACTIVE")} />휴식</label>}{canManage && <button className="member-withdraw-button" type="button" disabled={!canWithdraw} onClick={() => withdrawMember(member)}>탈퇴</button>}</div></div>;
    })}</div></section>
    {canManage && withdrawnMembers.length > 0 && <details className="management-panel withdrawn-members"><summary>탈퇴 회원 {withdrawnMembers.length}명</summary><div className="member-list">{withdrawnMembers.map(member => <div key={member.id}><div><b>{memberDisplayName(member)}</b><small>기존 활동 기록 보관 중</small></div><button className="member-restore-button" type="button" onClick={() => changeStatus(member.id, "ACTIVE")}>복구</button></div>)}</div></details>}
    <BottomNav />
  </main>;
}
