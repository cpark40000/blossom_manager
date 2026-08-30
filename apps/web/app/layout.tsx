import "./globals.css";

export const metadata = { title: "블라썸", description: "블라썸 풋살 동호회 관리" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ko"><body>{children}</body></html>;
}
