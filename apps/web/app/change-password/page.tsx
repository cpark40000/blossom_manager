"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { apiFetch } from "../lib/api";

export default function ChangePasswordPage() {
  const router = useRouter();
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault(); setError("");
    if (newPassword !== confirmation) { setError("새 비밀번호가 서로 일치하지 않습니다."); return; }
    setSaving(true);
    try {
      await apiFetch("/auth/change-password", { method: "POST", body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }) });
      router.replace("/calendar");
    } catch (cause) { setError(cause instanceof Error ? cause.message : "비밀번호를 변경하지 못했습니다."); }
    finally { setSaving(false); }
  }

  return <main className="auth-page"><header><p>계정 보호</p><h1>비밀번호 변경</h1></header>
    <section className="card"><p>원하는 경우 초기 비밀번호를 본인만 아는 8자 이상의 비밀번호로 변경할 수 있습니다.</p></section>
    <form className="card form" onSubmit={submit}>
      <label>현재 비밀번호<input type="password" autoComplete="current-password" value={currentPassword} onChange={event => setCurrentPassword(event.target.value)} required /></label>
      <label>새 비밀번호<input type="password" autoComplete="new-password" minLength={8} value={newPassword} onChange={event => setNewPassword(event.target.value)} required /></label>
      <label>새 비밀번호 확인<input type="password" autoComplete="new-password" minLength={8} value={confirmation} onChange={event => setConfirmation(event.target.value)} required /></label>
      {error && <p className="error">{error}</p>}
      <button disabled={saving}>{saving ? "변경 중…" : "비밀번호 변경"}</button>
    </form>
  </main>;
}
