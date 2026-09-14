"use client";

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import BottomNav from "../components/BottomNav";
import { ApiError, apiFetch, clubMonthKey, clubMonthUtcRange, Member, memberDisplayName } from "../lib/api";

type AttendanceDetail = { date: string; points: number };
type AttendanceStat = { member_id: string; eligible_events: number; attended_events: number; attendance_rate: number; attendance_details: AttendanceDetail[] };
type DutyStat = { member_id: string; nickname: string; assigned: Record<string, number>; fulfilled: Record<string, number>; substituted: Record<string, number> };
type Candidate = { member_id: string; nickname: string; score: number; previous_month_score: number; eligible: boolean; selectable: boolean; exclusion_reason: string | null; rank: number | null; is_tied: boolean };
type AwardData = { period_start: string; period_end: string; candidates: Candidate[]; winners: { member_id: string; score: number; award_type: string; decision_reason: string | null }[] };
type AwardHistoryEntry = { year: number; month: number; period_start: string; period_end: string; winners: { member_id: string; member_name: string; score: number; award_type: string }[] };
type StatisticsCategory = "AWARD" | "HISTORY" | "ATTENDANCE" | "VEST" | "WATER";
const reasonLabel: Record<string, string> = { INACTIVE: "휴식/비활동", NOT_JOINED: "가입 전", EXCLUDED_POSITION: "감독·코치/제외", COOLDOWN: "최근 3개월 수상" };
const categoryLabels: { value: StatisticsCategory; label: string }[] = [
  { value: "AWARD", label: "이번달 출석왕" },
  { value: "HISTORY", label: "역대 출석왕" },
  { value: "ATTENDANCE", label: "출석률 확인" },
  { value: "VEST", label: "조끼 당번" },
  { value: "WATER", label: "물 당번" },
];

function formatAwardDate(value: string) {
  const [, month, day] = value.split("-").map(Number);
  return `${month}월 ${day}일`;
}

function formatAttendanceDetailDate(value: string) {
  const [, month, day] = value.split("-").map(Number);
  return `${month}월 ${day}일`;
}

function buildDutyGroups(dutyType: "VEST" | "WATER", defaultMemberIds: string[], duties: DutyStat[], members: Member[]) {
  const statByMemberId = new Map(duties.map(item => [item.member_id, item]));
  const byPerformance = (left: Member, right: Member) =>
    (statByMemberId.get(right.id)?.fulfilled[dutyType] ?? 0) - (statByMemberId.get(left.id)?.fulfilled[dutyType] ?? 0)
    || left.name.localeCompare(right.name, "ko");
  const defaults = members
    .filter(member => member.status === "ACTIVE" && defaultMemberIds.includes(member.id))
    .sort(byPerformance);
  const helpers = members
    .filter(member => !defaultMemberIds.includes(member.id) && (statByMemberId.get(member.id)?.fulfilled[dutyType] ?? 0) > 0)
    .sort(byPerformance);
  return { defaults, helpers, statByMemberId };
}

export default function StatisticsPage() {
  const router = useRouter();
  const [month, setMonth] = useState(() => clubMonthKey());
  const [members, setMembers] = useState<Member[]>([]);
  const [attendance, setAttendance] = useState<AttendanceStat[]>([]);
  const [duties, setDuties] = useState<DutyStat[]>([]);
  const [vestDefaultMemberIds, setVestDefaultMemberIds] = useState<string[]>([]);
  const [waterDefaultMemberIds, setWaterDefaultMemberIds] = useState<string[]>([]);
  const [award, setAward] = useState<AwardData>({ period_start: "", period_end: "", candidates: [], winners: [] });
  const [awardHistory, setAwardHistory] = useState<AwardHistoryEntry[]>([]);
  const [historyYear, setHistoryYear] = useState("ALL");
  const [role, setRole] = useState("");
  const [selected, setSelected] = useState<string[]>([]);
  const [reason, setReason] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);
  const [category, setCategory] = useState<StatisticsCategory>("AWARD");
  const [attendanceDetailMemberId, setAttendanceDetailMemberId] = useState<string | null>(null);
  const [year, monthNumber] = month.split("-").map(Number);

  async function load() {
    setLoading(true); setMessage("");
    const { from, to } = clubMonthUtcRange(year, monthNumber);
    try {
      const [loadedMembers, loadedAttendance, loadedDuties, loadedAward, loadedAwardHistory, vestDefaults, waterDefaults, session] = await Promise.all([
        apiFetch<Member[]>("/members"),
        apiFetch<AttendanceStat[]>(`/statistics/attendance?year=${year}&month=${monthNumber}`),
        apiFetch<DutyStat[]>(`/statistics/duties?from_at=${encodeURIComponent(from)}&to_at=${encodeURIComponent(to)}`),
        apiFetch<AwardData>(`/awards/attendance?year=${year}&month=${monthNumber}`),
        apiFetch<AwardHistoryEntry[]>("/awards/attendance/history"),
        apiFetch<{ member_ids: string[] }>("/duties/defaults/VEST"),
        apiFetch<{ member_ids: string[] }>("/duties/defaults/WATER"),
        apiFetch<{ member: Member }>("/auth/me"),
      ]);
      setMembers(loadedMembers); setAttendance(loadedAttendance); setDuties(loadedDuties); setAward(loadedAward); setAwardHistory(loadedAwardHistory); setRole(session.member.system_role);
      setVestDefaultMemberIds(vestDefaults.member_ids);
      setWaterDefaultMemberIds(waterDefaults.member_ids);
      setSelected(loadedAward.winners.map(winner => winner.member_id));
      setReason(loadedAward.winners[0]?.decision_reason ?? "");
    } catch (cause) {
      if (cause instanceof ApiError && cause.status === 401) router.replace("/login");
      else setMessage(cause instanceof Error ? cause.message : "통계를 불러오지 못했습니다.");
    } finally { setLoading(false); }
  }
  useEffect(() => { load(); }, [month]);

  const displayName = useMemo(() => Object.fromEntries(members.map(member => [member.id, memberDisplayName(member)])), [members]);
  const sortedAttendance = useMemo(
    () => [...attendance].sort((left, right) =>
      right.attendance_rate - left.attendance_rate
      || (displayName[left.member_id] ?? "").localeCompare(displayName[right.member_id] ?? "", "ko")),
    [attendance, displayName],
  );
  const vestGroups = useMemo(() => buildDutyGroups("VEST", vestDefaultMemberIds, duties, members), [duties, members, vestDefaultMemberIds]);
  const waterGroups = useMemo(() => buildDutyGroups("WATER", waterDefaultMemberIds, duties, members), [duties, members, waterDefaultMemberIds]);
  const historyYears = useMemo(() => [...new Set(awardHistory.map(item => item.year))].sort((left, right) => right - left), [awardHistory]);
  const visibleAwardHistory = useMemo(() => awardHistory.filter(item => historyYear === "ALL" || item.year === Number(historyYear)), [awardHistory, historyYear]);
  const visibleAwardCandidates = useMemo(
    () => award.candidates.filter(item => item.score > 0 && item.exclusion_reason !== "EXCLUDED_POSITION"),
    [award.candidates],
  );
  const canDecide = role === "ADMIN" || role === "OPERATOR";
  const attendanceDetail = attendanceDetailMemberId ? attendance.find(item => item.member_id === attendanceDetailMemberId) ?? null : null;

  async function decide() {
    if (!selected.length) { setMessage("수상자를 한 명 이상 선택해주세요."); return; }
    try {
      await apiFetch(`/awards/attendance/${year}/${monthNumber}`, { method: "PUT", body: JSON.stringify({ member_ids: selected, decision_reason: reason || null }) });
      setMessage(selected.length > 1 ? "공동 출석왕을 저장했습니다." : "출석왕을 저장했습니다."); await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "수상 결과를 저장하지 못했습니다."); }
  }

  async function cancelDecision() {
    if (!window.confirm(`${year}년 ${monthNumber}월 출석왕 확정을 취소할까요?\n출석 기록과 점수는 그대로 유지됩니다.`)) return;
    try {
      await apiFetch(`/awards/attendance/${year}/${monthNumber}`, { method: "DELETE" });
      await load();
    } catch (cause) { setMessage(cause instanceof Error ? cause.message : "출석왕 확정을 취소하지 못했습니다."); }
  }

  return <main className="statistics-page"><header className="page-heading statistics-heading"><div><h1>통계·출석왕</h1><span>기록을 한눈에 확인하세요</span></div><input aria-label="통계 연도와 월 선택" className="month-input" type="month" value={month} onChange={event => setMonth(event.target.value)} /></header>
    {loading && <p className="muted">집계 중…</p>}{message && <p className="notice">{message}</p>}
    <div className="statistics-categories" role="navigation" aria-label="통계 카테고리">{categoryLabels.map(item => <button type="button" aria-pressed={category === item.value} className={category === item.value ? "active" : ""} onClick={() => setCategory(item.value)} key={item.value}>{item.label}</button>)}</div>
    {category === "ATTENDANCE" && <section className="statistics-panel attendance-statistics"><div className="statistics-section-heading"><div><h2>출석률 확인</h2><span>출석률 높은 순</span></div></div>{award.period_start && award.period_end && <p className="statistics-period">{formatAwardDate(award.period_start)}~{formatAwardDate(award.period_end)} · 공식 출석 일정</p>}<div className="stats-list attendance-stats">{sortedAttendance.map(item => <div key={item.member_id}><div className="attendance-stat-name"><div><b>{displayName[item.member_id] ?? "회원"}</b><button type="button" onClick={() => setAttendanceDetailMemberId(item.member_id)}>상세</button></div><span>{item.attended_events}/{item.eligible_events}일 참석</span></div><div className="attendance-stat-rate"><strong>{Math.round(item.attendance_rate * 100)}%</strong><span className="attendance-rate-track"><i style={{ width: `${Math.max(0, Math.min(100, item.attendance_rate * 100))}%` }} /></span></div></div>)}</div></section>}
    {category === "HISTORY" && <section className="statistics-panel history-statistics"><div className="history-heading"><div><h2>역대 출석왕</h2><span>최근 수상 기록부터</span></div><select aria-label="출석왕 연도" value={historyYear} onChange={event => setHistoryYear(event.target.value)}><option value="ALL">전체 연도</option>{historyYears.map(item => <option value={item} key={item}>{item}년</option>)}</select></div>
      {visibleAwardHistory.length > 0 ? <div className="award-history-list">{visibleAwardHistory.map(item => <article key={`${item.year}-${item.month}`}><div><b>{item.year}년 {item.month}월</b><small>{formatAwardDate(item.period_start)}~{formatAwardDate(item.period_end)}</small></div><p>{item.winners.map(winner => winner.member_name).join(", ")}</p>{item.winners.length > 1 && <span>공동 수상</span>}</article>)}</div> : <p className="muted">저장된 출석왕 기록이 없습니다.</p>}
    </section>}
    {category === "VEST" && <section className="statistics-panel duty-statistics"><div className="statistics-section-heading"><div><h2>조끼 당번</h2><span>수행 횟수 높은 순</span></div></div>
      <div className="stats-list duty-stats">{vestGroups.defaults.map(member => <div className="duty-stat" key={member.id}><b>{member.name}</b><span>{vestGroups.statByMemberId.get(member.id)?.fulfilled.VEST ?? 0}회</span></div>)}</div>
      <h3 className="helper-title">도움을 준 사람들 <span aria-hidden="true">♥</span></h3>
      {vestGroups.helpers.length > 0 ? <div className="stats-list duty-stats">{vestGroups.helpers.map(member => <div className="duty-stat" key={member.id}><b>{member.name}</b><span>{vestGroups.statByMemberId.get(member.id)?.fulfilled.VEST ?? 0}회</span></div>)}</div> : <p className="muted">아직 도움을 준 기록이 없습니다.</p>}
    </section>}
    {category === "WATER" && <section className="statistics-panel duty-statistics"><div className="statistics-section-heading"><div><h2>물 당번</h2><span>수행 횟수 높은 순</span></div></div>
      <div className="stats-list duty-stats">{waterGroups.defaults.map(member => <div className="duty-stat" key={member.id}><b>{member.name}</b><span>{waterGroups.statByMemberId.get(member.id)?.fulfilled.WATER ?? 0}회</span></div>)}</div>
      <h3 className="helper-title">도움을 준 사람들 <span aria-hidden="true">♥</span></h3>
      {waterGroups.helpers.length > 0 ? <div className="stats-list duty-stats">{waterGroups.helpers.map(member => <div className="duty-stat" key={member.id}><b>{member.name}</b><span>{waterGroups.statByMemberId.get(member.id)?.fulfilled.WATER ?? 0}회</span></div>)}</div> : <p className="muted">아직 도움을 준 기록이 없습니다.</p>}
    </section>}
    {category === "AWARD" && <section className="statistics-panel award-statistics"><div className="statistics-section-heading"><div><h2>이번달 출석왕</h2><span>점수와 순위를 확인하세요</span></div></div>{award.period_start && award.period_end && <p className="award-period"><span>선정 기간</span>{formatAwardDate(award.period_start)}~{formatAwardDate(award.period_end)}</p>}{visibleAwardCandidates.length > 0 ? <div className="candidate-list">{visibleAwardCandidates.map(item => <label className={[item.rank === 1 ? "top-candidate" : "compact", !item.eligible ? "excluded" : ""].filter(Boolean).join(" ")} key={item.member_id}><input type="checkbox" disabled={!canDecide || !item.selectable} checked={selected.includes(item.member_id)} onChange={event => setSelected(current => event.target.checked ? [...current, item.member_id] : current.filter(id => id !== item.member_id))} /><b>{item.rank ? `${item.is_tied ? "공동 " : ""}${item.rank}위 ` : ""}{displayName[item.member_id] ?? "회원"}</b><span>이번달 <strong>{item.score}점</strong> / 지난달 {item.previous_month_score}점</span>{item.selectable && <small>수상 결정 가능</small>}{item.exclusion_reason && <small>{reasonLabel[item.exclusion_reason] ?? item.exclusion_reason}</small>}</label>)}</div> : <p className="muted">이번달 출석 점수가 있는 회원이 없습니다.</p>}
      {canDecide && <div className="award-decision"><textarea placeholder="동점 또는 공동 수상 결정 사유" value={reason} onChange={event => setReason(event.target.value)} /><button onClick={decide}>수상 결과 저장</button></div>}
      {award.winners.length > 0 && <div className="winner-result"><p className="winner">현재 수상자: {award.winners.map(item => displayName[item.member_id] ?? "회원").join(", ")}</p>{canDecide && <button type="button" onClick={cancelDecision}>선정 취소</button>}</div>}
    </section>}
    {attendanceDetail && <div className="attendance-detail-backdrop" role="presentation" onClick={() => setAttendanceDetailMemberId(null)}><section className="attendance-detail-modal" role="dialog" aria-modal="true" aria-labelledby="attendance-detail-title" onClick={event => event.stopPropagation()}><header><div><span>출석 상세</span><h2 id="attendance-detail-title">{displayName[attendanceDetail.member_id] ?? "회원"}</h2></div><button type="button" aria-label="출석 상세 닫기" onClick={() => setAttendanceDetailMemberId(null)}>×</button></header>{award.period_start && award.period_end && <p>{formatAwardDate(award.period_start)}~{formatAwardDate(award.period_end)}</p>}<div className="attendance-detail-list">{attendanceDetail.attendance_details.length > 0 ? attendanceDetail.attendance_details.map(detail => <div key={detail.date}><span>{formatAttendanceDetailDate(detail.date)}</span><strong>{detail.points}점</strong></div>) : <p>참석 기록이 없습니다.</p>}</div><div className="attendance-detail-summary"><span>총 {attendanceDetail.attended_events}일 참석</span><button type="button" onClick={() => setAttendanceDetailMemberId(null)}>닫기</button></div></section></div>}
    <BottomNav />
  </main>;
}
