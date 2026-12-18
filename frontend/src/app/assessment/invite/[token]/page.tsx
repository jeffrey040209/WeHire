import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import { ExternalAssessmentPage } from "@/components/external-assessment-page";

export const metadata: Metadata = {
  title: "Your assessments | WeHire",
  robots: { index: false, follow: false },
  referrer: "no-referrer",
};

async function InviteContent({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  if (!/^[A-Za-z0-9_-]{43}$/.test(token)) notFound();
  return <ExternalAssessmentPage key={token} token={token} />;
}

export default function Page({ params }: { params: Promise<{ token: string }> }) {
  return <Suspense fallback={<p className="p-6 text-sm" role="status">Loading assessments…</p>}>
    <InviteContent params={params} />
  </Suspense>;
}
