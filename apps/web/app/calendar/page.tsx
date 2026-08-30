const dates = Array.from({ length: 30 }, (_, index) => index + 1);

export default function CalendarPage() {
  return <main><header><p>2026년 9월</p><h1>캘린더</h1></header><div className="calendar">{dates.map(day => <button key={day} className={day === 2 || day === 6 ? "scheduled" : ""}>{day}{day === 2 && <small>훈련</small>}{day === 6 && <small>강습</small>}</button>)}</div><nav><a>홈</a><a className="active">캘린더</a><a>출석</a><a>통계</a><a>내 정보</a></nav></main>;
}
