import type { Metadata } from "next";
import { CandidateProfileGate } from "@/components/candidate-profile-gate";

export const metadata: Metadata = { title: "Candidate account" };

export default function Layout({ children }: LayoutProps<"/candidate">) {
  return <>{children}<CandidateProfileGate /></>;
}
