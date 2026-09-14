"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, clearToken, Member, memberDisplayName, MemberStatus, Role } from "../lib/api";

type Position = "PRESIDENT" | "DIRECTOR" | "COACH" | "CAPTAIN" | "VICE_CAPTAIN" | "TREASURER";
type DutyType = "VEST" | "WATER";
type Assignment = { id: string; member_id: string; position: Position; started_at: string; ended_at: string | null };
type MemberAccount = { member_id: string; login_id: string; status: string };
const positionLabels: Record<Position, string> = { PRESIDENT: "회장", DIRECTOR: "감독", COACH: "코치", CAPTAIN: "주장", VICE_CAPTAIN: "부주장", TREASURER: "총무" };
const dutyLabels: Record<DutyType, string> = { VEST: "조끼", WATER: "물" };

function hasSameMembers(left: string[], right: string[]): boolean {
  return left.length === right.length && left.every(memberId => right.includes(memberId));
}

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
  const [defaultDuties, setDefaultDuties] = useState<Record<DutyType, string[]>>({ VEST: [], WATER: [] });
  const [savedDefaultDuties, setSavedDefaultDuties] = useState<Record<DutyType, string[]>>({ VEST: [], WATER: [] });
  const [savingDuty, setSavingDuty] = useState<DutyType | null>(null);
  const [withdrawMemberId, setWithdrawMemberId] = useState("");
  const [memberAccounts, setMemberAccounts] = useState<MemberAccount[]>([]);
  const [accountForm, setAccountForm] = useState({ member_id: "", login_id: "" });
  const [resetMemberId, setResetMemberId] = useState("");
  const [creatingMember, setCreatingMember] = useState(false);
  const [issuingAccount, setIssuingAccount] = useState(false);
  const [updatingMemberId, setUpdatingMemberId] = useState<string | null>(null);
  const [deletingMemberId, setDeletingMemberId] = useState<string | null>(null);
  const [memberQuery, setMemberQuery] = useState("");
  const [memberStatusFilter, setMemberStatusFilter] = useState<"ALL" | "ACTIVE" | "RESTING">("ALL");
  const [memberRoleFilter, setMemberRoleFilter] = useState<"ALL" | "MEMBER" | "STAFF">("ALL");

  async function load() {
    try {
      const session = await apiFetch<{ member: Member }>("/auth/me");
      const canLoadAccounts = session.member.system_role === "ADMIN" || session.member.system_role === "OPERATOR";
      const [loadedMembers, loadedPositions, vestDefaults, waterDefaults, loadedAccounts] = await Promise.all([
        apiFetch<Member[]>("/members"),
        apiFetch<Assignment[]>("/positions"),
        apiFetch<{ member_ids: string[] }>("/duties/defaults/VEST"),
        apiFetch<{ member_ids: string[] }>("/duties/defaults/WATER"),
        canLoadAccounts ? apiFetch<MemberAccount[]>("/member-accounts") : Promise.resolve([]),
      ]);
      setMembers(loadedMembers); setPositions(loadedPositions); setRole(session.member.system_role); setMe(session.member); setMemberAccounts(loadedAccounts);
      const loadedDefaults = { VEST: vestDefaults.member_ids, WATER: waterDefaults.member_ids };
      setDefaultDuties(loadedDefaults);
      setSavedDefaultDuties(loadedDefaults);
      setNickname(current => current || session.member.nickname || "");
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "회원 정보를 불러오지 못했습니다.");
    }
  }
  useEffect(() => { load(); }, []);
  const canManage = role === "ADMIN" || role === "OPERATOR";
  const currentMembers = useMemo(() => members.filter(member => member.status !== "LEFT"), [members]);
  const withdrawnMembers = useMemo(() => members.filter(member => member.status === "LEFT"), [members]);
  const membersWithoutAccount = useMemo(() => members.filter(member =>
    (member.status === "ACTIVE" || member.status === "RESTING")
    && !memberAccounts.some(account => account.member_id === member.id)
  ), [memberAccounts, members]);
  const membersWithAccount = useMemo(() => members.filter(member =>
    (member.status === "ACTIVE" || member.status === "RESTING")
    && memberAccounts.some(account => account.member_id === member.id && account.status === "ACTIVE")
  ), [memberAccounts, members]);
  const activePosition = useMemo(() => positions.reduce<Record<string, Position>>((result, item) => {
    if (item.started_at <= today && (!item.ended_at || item.ended_at >= today) && !result[item.member_id]) result[item.member_id] = item.position;
    return result;
  }, {}), [positions, today]);
  const visibleMembers = useMemo(() => {
    const query = memberQuery.trim().toLocaleLowerCase("ko-KR");
    return currentMembers.filter(member => {
      const isStaff = member.system_role !== "MEMBER" || Boolean(activePosition[member.id]);
      const matchesQuery = !query || `${member.name} ${member.nickname ?? ""}`.toLocaleLowerCase("ko-KR").includes(query);
      const matchesStatus = memberStatusFilter === "ALL" || member.status === memberStatusFilter;
      const matchesRole = memberRoleFilter === "ALL" || (memberRoleFilter === "STAFF" ? isStaff : !isStaff);
      return matchesQuery && matchesStatus && matchesRole;
    });
  }, [activePosition, currentMembers, memberQuery, memberRoleFilter, memberStatusFilter]);
  const withdrawableMembers = useMemo(() => members.filter(member => {
    const position = activePosition[member.id];
    return member.status !== "LEFT"
      && member.id !== me?.id
      && member.system_role !== "ADMIN"
      && position !== "DIRECTOR"
      && position !== "COACH";
  }), [activePosition, me?.id, members]);

  async function createMember(event: FormEvent) {
    event.preventDefault(); setMessage("");
    if (creatingMember) return;
    setCreatingMember(true);
    try {
      await apiFetch("/members", { method: "POST", body: JSON.stringify({ ...form, system_role: "MEMBER" }) });
      setForm({ name: "", login_id: "" });
      setMessage(form.login_id ? "회원 계정을 발급했습니다. 초기 비밀번호는 1234입니다." : "전화번호 없이 회원을 등록했습니다. 계정은 전화번호 등록 후 발급할 수 있습니다."); await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "회원 계정을 만들지 못했습니다."); }
    finally { setCreatingMember(false); }
  }

  async function issueAccount(event: FormEvent) {
    event.preventDefault(); setMessage("");
    if (issuingAccount || !accountForm.member_id) return;
    setIssuingAccount(true);
    try {
      await apiFetch(`/members/${accountForm.member_id}/account`, {
        method: "POST",
        body: JSON.stringify({ login_id: accountForm.login_id }),
      });
      setAccountForm({ member_id: "", login_id: "" });
      setMessage("로그인 계정을 발급했습니다. 초기 비밀번호는 1234입니다.");
      await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "로그인 계정을 발급하지 못했습니다."); }
    finally { setIssuingAccount(false); }
  }

  async function resetPassword() {
    if (!resetMemberId || updatingMemberId !== null) return;
    const member = members.find(item => item.id === resetMemberId);
    if (!member || !window.confirm(`${memberDisplayName(member)} 회원의 비밀번호를 1234로 재설정할까요?`)) return;
    setMessage(""); setUpdatingMemberId(member.id);
    try {
      await apiFetch(`/members/${member.id}/account/reset-password`, { method: "POST" });
      setResetMemberId("");
      setMessage("비밀번호를 초기값 1234로 재설정했습니다.");
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "비밀번호를 재설정하지 못했습니다."); }
    finally { setUpdatingMemberId(null); }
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

  async function changePosition(memberId: string, position: Position | null) {
    if (updatingMemberId !== null) return;
    setMessage("");
    setUpdatingMemberId(memberId);
    try { await apiFetch(`/members/${memberId}/position`, { method: "PUT", body: JSON.stringify({ position }) }); await load(); }
    catch (cause) { setMessage(cause instanceof Error ? cause.message : "직책을 변경하지 못했습니다."); }
    finally { setUpdatingMemberId(null); }
  }

  async function changeStatus(memberId: string, status: MemberStatus): Promise<boolean> {
    if (updatingMemberId !== null) return false;
    setMessage("");
    setUpdatingMemberId(memberId);
    try {
      await apiFetch(`/members/${memberId}`, { method: "PATCH", body: JSON.stringify({ status }) });
      await load();
      return true;
    } catch (cause) {
      setMessage(cause instanceof Error ? cause.message : "회원 상태를 변경하지 못했습니다.");
      return false;
    } finally { setUpdatingMemberId(null); }
  }

  async function withdrawMember(member: Member) {
    if (!window.confirm(`${memberDisplayName(member)} 회원을 탈퇴 처리할까요?\n기존 출석과 당번 기록은 유지됩니다.`)) return;
    if (await changeStatus(member.id, "LEFT")) setWithdrawMemberId("");
  }

  async function permanentlyDeleteMember(member: Member) {
    if (deletingMemberId !== null) return;
    if (!window.confirm(`${memberDisplayName(member)} 회원을 영구 삭제할까요?\n계정과 모든 개인 활동 기록이 삭제되며 복구할 수 없습니다.`)) return;
    setMessage("");
    setDeletingMemberId(member.id);
    try {
      await apiFetch(`/members/${member.id}/permanent`, { method: "DELETE" });
      await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "회원을 영구 삭제하지 못했습니다."); }
    finally { setDeletingMemberId(null); }
  }

  async function saveDefaultDuty(dutyType: DutyType) {
    setMessage("");
    setSavingDuty(dutyType);
    const selectedMemberIds = [...defaultDuties[dutyType]];
    try {
      const saved = await apiFetch<{ member_ids: string[] }>(`/duties/defaults/${dutyType}`, { method: "PUT", body: JSON.stringify({ member_ids: selectedMemberIds }) });
      setDefaultDuties(current => ({ ...current, [dutyType]: saved.member_ids }));
      setSavedDefaultDuties(current => ({ ...current, [dutyType]: saved.member_ids }));
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "기본 당번을 저장하지 못했습니다."); }
    finally { setSavingDuty(null); }
  }

  return <main className="members-page"><header className="page-heading members-heading"><div><h1>회원 관리</h1><span>{canManage ? "회원과 운영 설정을 한곳에서 관리하세요" : "내 계정과 회원 명단을 확인하세요"}</span></div><button className="logout-button" type="button" onClick={() => { clearToken(); router.replace("/login"); }}>로그아웃</button></header>
    {message && <p className="notice">{message}</p>}
    <section className="management-stack" aria-label="회원 관리 메뉴">
    <details className="management-panel" open={!me?.nickname}><summary><span><b>내 계정 설정</b><small>닉네임과 비밀번호 관리</small></span></summary><form className="form" onSubmit={saveNickname}>
      <p className="muted">활동 내역에는 이름(닉네임)으로 표시됩니다. 닉네임은 다른 회원과 중복될 수 없습니다.</p>
      <label>닉네임<input maxLength={100} value={nickname} onChange={e => { setNickname(e.target.value); setNicknameAvailable(null); }} /></label>
      <div className="action-row"><button type="button" className="secondary-action" onClick={checkNickname}>중복 확인</button><button disabled={nicknameAvailable !== true}>닉네임 저장</button></div>
      <Link className="secondary-button" href="/change-password">비밀번호 변경</Link>
    </form></details>
    {canManage && <details className="management-panel"><summary><span><b>회원·로그인 계정 등록</b><small>신규 회원 등록과 계정 발급</small></span></summary><div className="account-management"><form className="form" onSubmit={createMember}>
      <h3>새 회원 등록</h3>
      <label>이름<input required value={form.name} onChange={e => setForm(current => ({ ...current, name: e.target.value }))} /></label>
      <label>휴대폰 번호 (선택)<input type="tel" inputMode="numeric" autoComplete="tel" placeholder="나중에 입력 가능" value={form.login_id} onChange={e => setForm(current => ({ ...current, login_id: e.target.value }))} /></label>
      <p className="muted">전화번호가 없어도 회원 명단에 먼저 등록할 수 있습니다. 전화번호를 입력하면 로그인 아이디로 사용되며 초기 비밀번호는 1234입니다.</p>
      <button disabled={creatingMember}>{creatingMember ? "등록 중…" : "회원 등록"}</button>
    </form>
      {membersWithoutAccount.length > 0 && <form className="form existing-account-form" onSubmit={issueAccount}>
        <h3>기존 회원 로그인 계정 발급</h3>
        <label>회원<select required value={accountForm.member_id} onChange={e => setAccountForm(current => ({ ...current, member_id: e.target.value }))}><option value="">회원을 선택해주세요</option>{membersWithoutAccount.map(member => <option value={member.id} key={member.id}>{memberDisplayName(member)}</option>)}</select></label>
        <label>휴대폰 번호<input required type="tel" inputMode="numeric" autoComplete="tel" placeholder="01012345678" value={accountForm.login_id} onChange={e => setAccountForm(current => ({ ...current, login_id: e.target.value }))} /></label>
        <p className="muted">전화번호를 나중에 받은 회원에게 로그인 아이디와 초기 비밀번호 1234를 발급합니다.</p>
        <button disabled={issuingAccount}>{issuingAccount ? "발급 중…" : "로그인 계정 발급"}</button>
      </form>}
      {role === "ADMIN" && membersWithAccount.length > 0 && <div className="form account-reset-form">
        <h3>회원 비밀번호 초기화</h3>
        <label>회원<select value={resetMemberId} onChange={event => setResetMemberId(event.target.value)}><option value="">회원을 선택해주세요</option>{membersWithAccount.map(member => <option value={member.id} key={member.id}>{memberDisplayName(member)}</option>)}</select></label>
        <p className="muted">회원이 비밀번호를 잊은 경우에만 사용해주세요.</p>
        <button type="button" disabled={!resetMemberId || updatingMemberId !== null} onClick={resetPassword}>{updatingMemberId === resetMemberId ? "재설정 중…" : "1234로 재설정"}</button>
      </div>}
    </div></details>}
    {canManage && <details className="management-panel danger-panel"><summary><span><b>회원 탈퇴 관리</b><small>탈퇴, 복구 및 영구 삭제</small></span></summary><div className="form withdrawal-management">
      <p className="danger-guidance">탈퇴 시 활동 기록은 보관됩니다. 영구 삭제는 모든 개인 기록을 삭제하며 복구할 수 없습니다.</p>
      <label>탈퇴할 회원<select value={withdrawMemberId} onChange={event => setWithdrawMemberId(event.target.value)}><option value="">회원을 선택해주세요</option>{withdrawableMembers.map(member => <option value={member.id} key={member.id}>{memberDisplayName(member)}{activePosition[member.id] ? ` · ${positionLabels[activePosition[member.id]]}` : ""}</option>)}</select></label>
      <button className="danger-button" type="button" disabled={!withdrawMemberId} onClick={() => { const member = withdrawableMembers.find(item => item.id === withdrawMemberId); if (member) withdrawMember(member); }}>회원 탈퇴</button>
      {withdrawnMembers.length > 0 && <div className="withdrawn-member-list"><h3>탈퇴 회원 {withdrawnMembers.length}명</h3><div className="member-list">{withdrawnMembers.map(member => <div key={member.id}><div><b>{memberDisplayName(member)}</b><small>기존 활동 기록 보관 중</small></div><div className="withdrawn-member-actions"><button className="member-restore-button" disabled={updatingMemberId !== null || deletingMemberId !== null} type="button" onClick={() => changeStatus(member.id, "ACTIVE")}>{updatingMemberId === member.id ? "복구 중…" : "복구"}</button><button className="member-delete-button" disabled={updatingMemberId !== null || deletingMemberId !== null} type="button" onClick={() => permanentlyDeleteMember(member)}>{deletingMemberId === member.id ? "삭제 중…" : "영구 삭제"}</button></div></div>)}</div></div>}
    </div></details>}
    {canManage && <details className="management-panel"><summary><span><b>기본 당번 관리</b><small>일정 생성 시 자동 배정할 회원</small></span></summary>
      <p className="muted">새 일정을 만들 때 선택된 회원이 해당 당번으로 자동 배정됩니다.</p>
      {(["VEST", "WATER"] as DutyType[]).map(dutyType => {
        const isSaved = hasSameMembers(defaultDuties[dutyType], savedDefaultDuties[dutyType]);
        const isSaving = savingDuty === dutyType;
        return <div className="duty-card default-duty-card" key={dutyType}>
          <div className="default-duty-heading"><h3>{dutyLabels[dutyType]} 당번 <span>{defaultDuties[dutyType].length}명</span></h3><button className={`small-button${isSaved ? " saved" : ""}`} disabled={isSaved || savingDuty !== null} type="button" onClick={() => saveDefaultDuty(dutyType)}>{isSaving ? "저장 중…" : isSaved ? "저장 완료" : "저장"}</button></div>
          <div className="member-checks">{members.filter(member => member.status === "ACTIVE").map(member => <label key={member.id}>
            <input type="checkbox" disabled={savingDuty !== null} checked={defaultDuties[dutyType].includes(member.id)} onChange={event => setDefaultDuties(current => ({ ...current, [dutyType]: event.target.checked ? [...current[dutyType], member.id] : current[dutyType].filter(id => id !== member.id) }))} />
            {memberDisplayName(member)}
          </label>)}</div>
        </div>;
      })}
    </details>}
    {role === "ADMIN" && <details className="management-panel face-labeling-entry"><summary><span><b>얼굴 인식 추가 라벨링</b><small>관리자 전용 개발 도구</small></span></summary><div className="face-labeling-content"><p className="muted">단체 사진의 얼굴과 회원 이름을 연결하고 인식 모델을 관리합니다.</p><Link className="button" href="/face-labeling">얼굴 라벨링 열기</Link></div></details>}
    </section>
    <section className="members-directory"><div className="members-list-heading"><div><h2>회원</h2><span>{currentMembers.length}명</span></div>{canManage && <small>권한과 휴식 상태는 선택 즉시 저장됩니다</small>}</div>
      <div className="member-tools"><label className="member-search"><span className="sr-only">회원 검색</span><input type="search" placeholder="이름 또는 닉네임 검색" value={memberQuery} onChange={event => setMemberQuery(event.target.value)} /></label>
        <div className="member-filter-row"><div className="member-filter-group" aria-label="상태 필터">{([{"value":"ALL","label":"전체"},{"value":"ACTIVE","label":"활동"},{"value":"RESTING","label":"휴식"}] as const).map(filter => <button type="button" key={filter.value} aria-pressed={memberStatusFilter === filter.value} onClick={() => setMemberStatusFilter(filter.value)}>{filter.label}</button>)}</div><div className="member-filter-group" aria-label="역할 필터">{([{"value":"ALL","label":"모두"},{"value":"MEMBER","label":"회원"},{"value":"STAFF","label":"운영진"}] as const).map(filter => <button type="button" key={filter.value} aria-pressed={memberRoleFilter === filter.value} onClick={() => setMemberRoleFilter(filter.value)}>{filter.label}</button>)}</div></div>
      </div>
      <p className="member-result-count">검색 결과 {visibleMembers.length}명</p>
      <div className="member-list">{visibleMembers.map(member => {
      const position = activePosition[member.id];
      const fixedRole = member.system_role === "ADMIN" ? "관리자" : position === "DIRECTOR" || position === "COACH" ? positionLabels[position] : null;
      return <div className={`${member.status === "RESTING" ? "resting " : ""}${updatingMemberId === member.id ? "updating" : ""}`} key={member.id}><div className="member-identity"><div className="member-name-row"><b>{memberDisplayName(member)}</b>{member.status === "RESTING" && <span className="member-status-badge">휴식</span>}</div>{!member.nickname && <small>닉네임 미설정</small>}</div><div className="member-actions">{fixedRole ? <span className="fixed-role">{fixedRole}</span> : canManage ? <select aria-label={`${member.name} 직책`} disabled={updatingMemberId !== null || deletingMemberId !== null} value={position ?? "MEMBER"} onChange={event => changePosition(member.id, event.target.value === "MEMBER" ? null : event.target.value as Position)}><option value="MEMBER">회원</option><option value="PRESIDENT">회장</option><option value="CAPTAIN">주장</option><option value="VICE_CAPTAIN">부주장</option><option value="TREASURER">총무</option></select> : <span>{position ? positionLabels[position] : "회원"}</span>}{canManage && <label className="rest-toggle"><input aria-label={`${memberDisplayName(member)} 휴식 상태`} type="checkbox" checked={member.status === "RESTING"} disabled={updatingMemberId !== null || deletingMemberId !== null || (role !== "ADMIN" && member.system_role === "ADMIN")} onChange={event => changeStatus(member.id, event.target.checked ? "RESTING" : "ACTIVE")} /><span>{updatingMemberId === member.id ? "저장 중" : "휴식"}</span></label>}</div></div>;
    })}{visibleMembers.length === 0 && <div className="member-empty-state"><b>조건에 맞는 회원이 없습니다.</b><small>검색어나 필터를 변경해주세요.</small></div>}</div></section>
    <BottomNav />
  </main>;
}
