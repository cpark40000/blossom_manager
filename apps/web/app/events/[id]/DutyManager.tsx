"use client";

import { useEffect, useState } from "react";
import { apiFetch, Member, memberDisplayName, Role } from "../../lib/api";

type DutyType = "VEST" | "WATER";
type DutyRecord = { id: string; duty_type: DutyType; member_id: string; recorded_by?: string };
type Overview = { assignments: DutyRecord[]; fulfillments: DutyRecord[] };
const labels: Record<DutyType, string> = { VEST: "조끼", WATER: "물" };

export default function DutyManager({ eventId, members, role, canRecordFulfillment }: { eventId: string; members: Member[]; role: Role; canRecordFulfillment: boolean }) {
  const [overview, setOverview] = useState<Overview>({ assignments: [], fulfillments: [] });
  const [draft, setDraft] = useState<Record<DutyType, string[]>>({ VEST: [], WATER: [] });
  const [substitute, setSubstitute] = useState<Record<DutyType, string>>({ VEST: "", WATER: "" });
  const [message, setMessage] = useState("");
  const canAssign = role === "ADMIN" || role === "OPERATOR";

  async function reload() {
    const loaded = await apiFetch<Overview>(`/events/${eventId}/duties`);
    setOverview(loaded);
    setDraft({
      VEST: loaded.assignments.filter(item => item.duty_type === "VEST").map(item => item.member_id),
      WATER: loaded.assignments.filter(item => item.duty_type === "WATER").map(item => item.member_id),
    });
  }
  useEffect(() => { reload().catch(() => setMessage("당번 정보를 불러오지 못했습니다.")); }, [eventId]);

  async function saveAssignments(type: DutyType) {
    try {
      await apiFetch(`/events/${eventId}/duties/${type}/assignments`, { method: "PUT", body: JSON.stringify({ member_ids: draft[type] }) });
      await reload(); setMessage(`${labels[type]} 사전 당번을 저장했습니다.`);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "당번을 저장하지 못했습니다."); }
  }

  async function toggleFulfillment(type: DutyType, memberId: string) {
    if (!canRecordFulfillment) return;
    const existing = overview.fulfillments.find(item => item.duty_type === type && item.member_id === memberId);
    try {
      if (existing) await apiFetch(`/events/${eventId}/duties/fulfillments/${existing.id}`, { method: "DELETE" });
      else await apiFetch(`/events/${eventId}/duties/fulfillments`, { method: "POST", body: JSON.stringify({ duty_type: type, member_id: memberId }) });
      await reload(); setMessage(`${labels[type]} 실제 수행 기록을 반영했습니다.`);
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "수행 기록을 변경하지 못했습니다."); }
  }

  return <section><h2>조끼·물 당번</h2><p className="muted">당번이 아니어도 실제로 가져온 회원을 대타로 기록할 수 있습니다.</p>
    {!canRecordFulfillment && <p className="notice">미래 일정은 당번 사전 지정만 가능하며, 실제 수행자는 일정 당일부터 입력할 수 있습니다.</p>}
    {(["VEST", "WATER"] as DutyType[]).map(type => {
      const assigned = overview.assignments.filter(item => item.duty_type === type).map(item => item.member_id);
      const fulfilled = overview.fulfillments.filter(item => item.duty_type === type).map(item => item.member_id);
      const others = members.filter(member => !assigned.includes(member.id));
      return <div className="duty-card" key={type}><h3>{labels[type]} 당번</h3>
        {canAssign && <details><summary>사전 당번 지정 ({draft[type].length}명)</summary><div className="member-checks">{members.map(member => <label key={member.id}><input type="checkbox" checked={draft[type].includes(member.id)} onChange={e => setDraft(current => ({ ...current, [type]: e.target.checked ? [...current[type], member.id] : current[type].filter(id => id !== member.id) }))} />{memberDisplayName(member)}</label>)}</div><button className="small-button" onClick={() => saveAssignments(type)}>배정 저장</button></details>}
        <p className="duty-label">실제 수행자</p><div className="chips">{assigned.length ? assigned.map(memberId => {
          const member = members.find(item => item.id === memberId); const done = fulfilled.includes(memberId);
          return <button disabled={!canRecordFulfillment} className={done ? "done" : ""} onClick={() => toggleFulfillment(type, memberId)} key={memberId}>{done ? "✓ " : ""}{member ? memberDisplayName(member) : "회원"}</button>;
        }) : <span className="muted">지정된 당번 없음</span>}</div>
        <div className="substitute-row"><select disabled={!canRecordFulfillment} value={substitute[type]} onChange={e => setSubstitute(current => ({ ...current, [type]: e.target.value }))}><option value="">기타 수행자(대타) 선택</option>{others.map(member => <option value={member.id} key={member.id}>{memberDisplayName(member)}</option>)}</select><button disabled={!canRecordFulfillment || !substitute[type]} onClick={() => toggleFulfillment(type, substitute[type])}>기록</button></div>
        {fulfilled.filter(id => !assigned.includes(id)).length > 0 && <p className="substitute-list">대타: {fulfilled.filter(id => !assigned.includes(id)).map(id => { const member = members.find(item => item.id === id); return member ? memberDisplayName(member) : "회원"; }).join(", ")}</p>}
      </div>;
    })}
    {message && <p className="notice">{message}</p>}
  </section>;
}
