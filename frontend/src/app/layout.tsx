import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Nexus AI — Conversational AI Platform",
  description:
    "Agentic conversational AI platform with persistent conversations, document RAG, and long-term user memory.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" className="dark">
      <body className="min-h-screen bg-[#0b0d12] text-[#e6e9ef] antialiased">{children}</body>
    </html>
  );
}
