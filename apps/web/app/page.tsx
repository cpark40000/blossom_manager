const events = ["9/2 수요일 훈련 · 20:00", "9/6 일요일 강습 · 18:00"];

export default function HomePage() {
  return <main>
    <header><p>블라썸 풋살</p><h1>이번 주 일정</h1></header>
    <section className="card"><strong>{events[0]}</strong><p>블라썸 풋살장 · 공식 일정 · 강습</p><Link className="button" href="/attendance">일정 보기</Link></section>
    <section><h2>운영 현황</h2><div className="grid"><article>출석 미확정<strong>1건</strong></article><article>당번 미지정<strong>2건</strong></article><article>사진 확인<strong>0건</strong></article></div></section>
    <section><h2>다가오는 일정</h2>{events.map(event => <div className="event" key={event}>{event}</div>)}</section>
    <nav><Link className="active" href="/">홈</Link><Link href="/calendar">캘린더</Link><Link href="/attendance">출석</Link><a>통계</a><a>내 정보</a></nav>
  </main>;
}
import Link from "next/link";
