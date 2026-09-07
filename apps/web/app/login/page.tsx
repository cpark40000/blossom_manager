"use client";

import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { apiBaseUrl, setToken } from "../lib/api";

export default function LoginPage() {
  const router = useRouter();
  const [loginId, setLoginId] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setLoading(true); setError("");
    try {
      const response = await fetch(`${apiBaseUrl()}/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ login_id: loginId, password }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? "로그인에 실패했습니다.");
      setToken(body.access_token);
      router.replace(body.must_change_password ? "/change-password" : "/calendar");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "API 서버 연결을 확인해주세요.");
    } finally { setLoading(false); }
  }

  return <main className="auth-page">
    <header><p>블라썸 풋살</p><h1>로그인</h1></header>
    <form className="card form" onSubmit={submit}>
      <label>아이디 (핸드폰 번호)<input value={loginId} onChange={event => setLoginId(event.target.value)} autoComplete="username" required /></label>
      <label>비밀번호<input type="password" value={password} onChange={event => setPassword(event.target.value)} autoComplete="current-password" required /></label>
      {error && <p className="error">{error}</p>}
      <button disabled={loading}>{loading ? "로그인 중…" : "로그인"}</button>
    </form>
  </main>;
}
