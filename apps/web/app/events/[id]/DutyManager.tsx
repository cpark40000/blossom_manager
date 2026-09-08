"use client";

import { useEffect, useState } from "react";
import { apiFetch, Member, memberDisplayName } from "../../lib/api";

type DutyType = "VEST" | "WATER";
type DutyRecord = { id: string; duty_type: DutyType; member_id: string; recorded_by?: string };
type Overview = { assignments: DutyRecord[]; fulfillments: DutyRecord[] };
const labels: Record<DutyType, string> = { VEST: "조끼", WATER: "물" };

export default function DutyManager({ eventId, members, canRecordFulfillment }: { eventId: string; members: Member[]; canRecordFulfillment: boolean }) {
  const [overview, setOverview] = useState<Overview>({ assignments: [], fulfillments: [] });
  const [defaultDutyMemberIds, setDefaultDutyMemberIds] = useState<Record<DutyType, string[]>>({ VEST: [], WATER: [] });
  const [fulfillmentDraft, setFulfillmentDraft] = useState<Record<DutyType, string[]>>({ VEST: [], WATER: [] });
  const [substitute, setSubstitute] = useState<Record<DutyType, string>>({ VEST: "", WATER: "" });
  const [savingDuty, setSavingDuty] = useState<DutyType | null>(null);
  const [message, setMessage] = useState("");

  async function reload() {
    const [loaded, vestDefaults, waterDefaults] = await Promise.all([
      apiFetch<Overview>(`/events/${eventId}/duties`),
      apiFetch<{ member_ids: string[] }>("/duties/defaults/VEST"),
      apiFetch<{ member_ids: string[] }>("/duties/defaults/WATER"),
    ]);
    setOverview(loaded);
    setDefaultDutyMemberIds({ VEST: vestDefaults.member_ids, WATER: waterDefaults.member_ids });
    setFulfillmentDraft({
      VEST: loaded.fulfillments.filter(item => item.duty_type === "VEST").map(item => item.member_id),
      WATER: loaded.fulfillments.filter(item => item.duty_type === "WATER").map(item => item.member_id),
    });
  }
  useEffect(() => { reload().catch(() => setMessage("당번 정보를 불러오지 못했습니다.")); }, [eventId]);

  function toggleFulfillment(type: DutyType, memberId: string) {
    if (!canRecordFulfillment) return;
    setFulfillmentDraft(current => ({
      ...current,
      [type]: current[type].includes(memberId) ? current[type].filter(id => id !== memberId) : [...current[type], memberId],
    }));
  }

  async function confirmFulfillment(type: DutyType) {
    setMessage("");
    setSavingDuty(type);
    const confirmedMemberIds = [...fulfillmentDraft[type]];
    try {
      await apiFetch(`/events/${eventId}/duties/${type}/fulfillments`, { method: "PUT", body: JSON.stringify({ member_ids: confirmedMemberIds }) });
      setOverview(current => ({
        ...current,
        fulfillments: [
          ...current.fulfillments.filter(item => item.duty_type !== type),
          ...confirmedMemberIds.map(memberId => ({ id: "", duty_type: type, member_id: memberId })),
        ],
      }));
    } catch (reason) { setMessage(reason instanceof Error ? reason.message : "수행자를 확정하지 못했습니다."); }
    finally { setSavingDuty(null); }
  }

  return <section><h2>조끼·물 당번</h2><p className="muted">고정 당번을 선택하거나, 실제로 가져온 다른 회원을 대타로 선택할 수 있습니다.</p>
    {(["VEST", "WATER"] as DutyType[]).map(type => {
      const activeMemberIds = new Set(members.map(member => member.id));
      const defaultIds = new Set(defaultDutyMemberIds[type]);
      const assigned = members.filter(member => defaultIds.has(member.id)).map(member => member.id);
      const fulfilled = fulfillmentDraft[type];
      const confirmed = overview.fulfillments.filter(item => item.duty_type === type).map(item => item.member_id);
      const substituteIds = fulfilled.filter(id => activeMemberIds.has(id) && !assigned.includes(id));
      const others = members.filter(member => !assigned.includes(member.id) && !fulfilled.includes(member.id));
      const hasChanges = fulfilled.length !== confirmed.length || fulfilled.some(id => !confirmed.includes(id));
      const isConfirmed = fulfilled.length > 0 && !hasChanges;
      const isSaving = savingDuty === type;
      return <div className="duty-card" key={type}><div className="duty-card-heading"><h3>{labels[type]} 당번</h3><button className={`duty-confirm${isConfirmed ? " confirmed" : ""}`} disabled={!canRecordFulfillment || fulfilled.length === 0 || isConfirmed || savingDuty !== null} onClick={() => confirmFulfillment(type)}>{isSaving ? "확정 중…" : isConfirmed ? "확정완료" : "확정하기"}</button></div>
        <p className="duty-label">실제 수행자</p><div className="chips">{assigned.length ? assigned.map(memberId => {
          const member = members.find(item => item.id === memberId); const done = fulfilled.includes(memberId);
          return <button disabled={!canRecordFulfillment} className={done ? "done" : ""} onClick={() => toggleFulfillment(type, memberId)} key={memberId}>{done ? "✓ " : ""}{member ? memberDisplayName(member) : "회원"}</button>;
        }) : <span className="muted">지정된 당번 없음</span>}</div>
        <div className="substitute-row"><select disabled={!canRecordFulfillment} value={substitute[type]} onChange={e => setSubstitute(current => ({ ...current, [type]: e.target.value }))}><option value="">기타 수행자(대타) 선택</option>{others.map(member => <option value={member.id} key={member.id}>{memberDisplayName(member)}</option>)}</select><button disabled={!canRecordFulfillment || !substitute[type]} onClick={() => { toggleFulfillment(type, substitute[type]); setSubstitute(current => ({ ...current, [type]: "" })); }}>선택</button></div>
        {substituteIds.length > 0 && <div className="chips">{substituteIds.map(id => { const member = members.find(item => item.id === id); return <button disabled={!canRecordFulfillment} className="done" onClick={() => toggleFulfillment(type, id)} key={id}>✓ {member ? memberDisplayName(member) : "회원"}</button>; })}</div>}
      </div>;
    })}
    {message && <p className="notice">{message}</p>}
  </section>;
}
