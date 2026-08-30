import "./globals.css";
import ServiceWorkerRegistration from "./components/ServiceWorkerRegistration";

export const metadata = {
  title: "블라썸",
  description: "블라썸 풋살 동호회 일정·출석·당번 관리",
  manifest: "/manifest.webmanifest",
  icons: { icon: "/icon.svg", apple: "/icon.svg" },
};
export const viewport = { themeColor: "#e11d48" };

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return <html lang="ko"><body>{children}<ServiceWorkerRegistration /></body></html>;
}
