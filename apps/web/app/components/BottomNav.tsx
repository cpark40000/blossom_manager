"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";

const items = [
  ["/", "홈"],
  ["/calendar", "캘린더"],
  ["/attendance", "출석"],
  ["/statistics", "통계"],
] as const;

export default function BottomNav() {
  const pathname = usePathname();
  return <nav>
    {items.map(([href, label]) => <Link className={pathname === href ? "active" : ""} href={href} key={href}>{label}</Link>)}
    <span>내 정보</span>
  </nav>;
}
