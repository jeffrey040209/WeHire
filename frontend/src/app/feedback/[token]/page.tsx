import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { PublicFeedback } from "@/components/public-feedback";

export const metadata: Metadata = {
  title: "Interview feedback | WeHire",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

async function Content({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) notFound();
  return <PublicFeedback key={token} token={token} />;
}

export default function Page({ params }: { params: Promise<{ token: string }> }) {
  return <Suspense fallback={<p className="p-6 text-sm" role="status">Loading your feedback form…</p>}>
    <Content params={params} />
  </Suspense>;
}
