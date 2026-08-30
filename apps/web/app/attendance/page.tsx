const members = ["김민수", "박지수", "이현우", "최유진", "정다은"];

export default function AttendancePage() {
  return <main><header><p>9월 2일 수요일</p><h1>수동 출석</h1></header><section className="card"><strong>훈련 및 강습 · 20:00</strong><p>사진은 참고용이며, 아래 확정 기록만 공식 출석에 반영됩니다.</p></section>{members.map((member, index) => <div className="event" key={member}>{member} · {index < 3 ? "출석" : "미확인"}</div>)}<button>출석 확정</button><nav><Link href="/">홈</Link><Link href="/calendar">캘린더</Link><Link className="active" href="/attendance">출석</Link><a>통계</a><a>내 정보</a></nav></main>;
}
import Link from "next/link";
