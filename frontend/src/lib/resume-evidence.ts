export { adminRequest as evidenceRequest } from "@/lib/admin-api";

export type StaffApplication = { application_id: number; candidate_email: string; candidate_name?: string | null; candidate_phone?: string | null; is_external?: boolean; created_at: string };
export type ApplicationList = {
  vacancy: { id: number; title: string; status: string };
  items: StaffApplication[]; total: number; limit: number; offset: number;
};
export type ResumeDocument = {
  id: number; application_id: number; configuration_id: number; version: number;
  original_filename: string; file_type: string; size_bytes: number; created_at: string;
  text_status: string; security_status: string;
};
export type ExtractionJob = {
  id: number; status: "queued" | "running" | "succeeded" | "failed";
  attempts: number; max_attempts: number; created_at: string;
  failure_reason: string | null; superseded: boolean;
  llm_usage: { call_count: number; reported_totals: { total_tokens: number | null }; unknown_usage_calls: number };
};
export type EvidenceSource = { id: number; segment_key: string; location: string; page: number | null; method: string; text: string };
export type EvidenceFact = {
  id: number; category: "skills" | "employment" | "projects" | "education";
  fields: Record<string, string | string[] | null>;
  citations: { source_id: number; segment_key: string; quote: string }[];
};
export type EvidenceRun = {
  id: number; job_id: number; document_version: number; created_at: string;
  superseded_at_completion: boolean; sources: EvidenceSource[]; evidence: EvidenceFact[];
};
export type EvidenceResponse = { document_id: number; document_version: number; superseded: boolean; items: EvidenceRun[] };
