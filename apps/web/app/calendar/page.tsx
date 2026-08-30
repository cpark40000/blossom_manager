const dates = Array.from({ length: 30 }, (_, index) => index + 1);

export default function CalendarPage() {
  return <main><header><p>2026년 9월</p><h1>캘린더</h1></header><div className="calendar">{dates.map(day => <Link href={day === 2 ? "/attendance" : "/calendar"} key={day} className={day === 2 || day === 6 ? "scheduled" : ""}>{day}{day === 2 && <small>훈련</small>}{day === 6 && <small>강습</small>}</Link>)}</div><nav><Link href="/">홈</Link><Link className="active" href="/calendar">캘린더</Link><Link href="/attendance">출석</Link><a>통계</a><a>내 정보</a></nav></main>;
}
import Link from "next/link";
