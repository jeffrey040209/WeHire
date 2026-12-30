"use client";
import { useCallback, useEffect, useRef, useState } from "react";
import { adminRequest as request } from "@/lib/admin-api";
import type { ChatMessage, ChatPhase, Reference, Attachment, AssistantAction, ResultChart } from "./contracts";
import { deriveThinking, type Thinking, type ToolCallReceipt } from "./thinking";

/** title: the first question asked (null before anything was asked); last_at: the latest message, for ordering. */
type Conversation = { id: number; created_at: string; title?: string | null; last_at?: string | null };
type History = {
  pending_job_id: number | null;
  latest_job_id?: number | null;
  items: {
    id: number;
    role: "user" | "assistant";
    content: string;
    references: Reference[];
    attachments?: Attachment[];
    results?: ResultChart[];
    actions?: AssistantAction[];
    stopped?: boolean;
    created_at?: string | null;
  }[];
};
export type DiagnosticCall = {
  attempt: number;
  call_number: number;
  call_purpose: string;
  validation_errors?: { type: string; path?: (string | number)[] }[] | null;
  validation_status: string;
  status: string;
};
type Status = {
  llm_calls?: DiagnosticCall[];
  id: number;
  status: string;
  failure_reason: string | null;
  stopped?: boolean;
  result: { answer: string; references: Reference[] } | null;
  tool_calls?: ToolCallReceipt[];
};
export function useConversation() {
  const [messages, setMessages] = useState<ChatMessage[]>([]),
    [phase, setPhase] = useState<ChatPhase>("idle");
  const [conversations, setConversations] = useState<Conversation[]>([]),
    [conversation, setConversation] = useState<number | null>(null),
    [error, setError] = useState("");
  const [diagnostics, setDiagnostics] = useState<DiagnosticCall[]>([]);
  const [jobId, setJobId] = useState<number | null>(null);
  const [thinking, setThinking] = useState<Thinking | null>(null);
  const alive = useRef(true),
    pending = useRef(false),
    timer = useRef<ReturnType<typeof setTimeout> | null>(null),
    ticket = useRef<{ text: string; key: string } | null>(null),
    // The job being answered, and whether staff asked to stop it.
    active = useRef<{ job: number; cid: number } | null>(null),
    stopping = useRef(false);
  /** reveal: mark assistant answers that were not on screen before, so they type in. */
  const load = useCallback(async (id: number, reveal = false) => {
    const h = await request<History>(
      `/staff/assistant/conversations/${id}/messages`,
    );
    if (alive.current) {
      setConversation(id);
      const arrivedAt = Date.now();
      setMessages((shown) => {
        const known = new Set(shown.map((m) => m.id));
        return h.items.map((m) => ({
          id: String(m.id),
          role: m.role,
          text: m.content,
          status: "done",
          references: m.references,
          attachments: m.attachments ?? [],
          results: m.results ?? [],
          stopped: m.stopped ?? false,
          actions: m.actions ?? [],
          at: m.created_at ?? undefined,
          arrivedAt: reveal && m.role === "assistant" && !known.has(String(m.id)) ? arrivedAt : undefined,
        }));
      });
    }
  }, []);
  const poll = useCallback(
    async function pollJob(id: number, cid: number) {
      active.current = { job: id, cid };
      try {
        const job = await request<Status>(`/staff/assistant/jobs/${id}`);
        if (!alive.current || stopping.current) return;
        setJobId(job.id);
        setDiagnostics(
          (job.llm_calls ?? []).filter((c) => c.validation_status === "failed"),
        );
        if (["queued", "running"].includes(job.status)) {
          setThinking(deriveThinking(job));
          // Short interval so each step shows as it happens; the request is a cheap indexed read.
          timer.current = setTimeout(() => void pollJob(id, cid), 900);
          return;
        }
        setThinking(null);
        active.current = null;
        if (job.status === "succeeded" && job.result) await load(cid, true);
        else if (!job.stopped)
          setError(
            job.failure_reason ||
              "The response could not be completed. You can try a new message.",
          );
        pending.current = false;
        setPhase("idle");
        ticket.current = null;
      } catch (e) {
        if (alive.current && !stopping.current) {
          setError((e as Error).message);
          pending.current = false;
          setThinking(null);
          setPhase("idle");
        }
      }
    },
    [load],
  );
  /** Ask the server to stop the job; an answer that was already saved is still shown. */
  const cancel = useCallback(async (job: number, cid: number) => {
    try {
      await request<Status>(`/staff/assistant/jobs/${job}/stop`, "POST");
      // Reload either way: shows the answer if it finished first, otherwise marks the question stopped.
      if (alive.current) await load(cid);
    } catch (e) {
      if (alive.current) setError((e as Error).message);
    } finally {
      active.current = null;
      stopping.current = false;
      pending.current = false;
      ticket.current = null;
      if (alive.current) { setThinking(null); setPhase("idle"); }
    }
  }, [load]);
  useEffect(() => {
    alive.current = true;
    void request<{ items: Conversation[] }>("/staff/assistant/conversations")
      .then(async (data) => {
        if (!alive.current) return;
        setConversations(data.items);
        if (data.items[0]) {
          const cid = data.items[0].id;
          await load(cid);
          const h = await request<History>(
            `/staff/assistant/conversations/${cid}/messages`,
          );
          if ((h.pending_job_id || h.latest_job_id) && alive.current) {
            pending.current = true;
            setPhase("typing");
            void poll((h.pending_job_id || h.latest_job_id)!, cid);
          }
        }
      })
      .catch((e) => {
        if (alive.current) setError(e.message);
      });
    return () => {
      alive.current = false;
      if (timer.current) clearTimeout(timer.current);
    };
  }, [load, poll]);
  async function send(raw: string) {
    const text = raw.trim();
    if (!text || pending.current) return;
    pending.current = true;
    stopping.current = false;
    setPhase("typing");
    setThinking({ current: "Understanding your request", done: [] });
    setError("");
    setDiagnostics([]);
    setJobId(null);
    try {
      let cid = conversation;
      if (cid === null) {
        const created = await request<Conversation>(
          "/staff/assistant/conversations",
          "POST",
        );
        cid = created.id;
        if (alive.current) {
          setConversation(cid);
          setConversations((items) => [created, ...items]);
        }
      }
      if (ticket.current?.text !== text)
        ticket.current = { text, key: crypto.randomUUID() };
      const job = await request<Status>(
        `/staff/assistant/conversations/${cid}/messages`,
        "POST",
        { content: text },
        { "Idempotency-Key": ticket.current.key },
      );
      if (!alive.current) return;
      // Name a new conversation after its first question and move it to the top of the history, as the server will.
      const sentTo = cid;
      setConversations((items) => {
        const found = items.find((c) => c.id === sentTo);
        if (!found) return items;
        const next = { ...found, title: found.title ?? text.split(/\s+/).join(" "), last_at: new Date().toISOString() };
        return [next, ...items.filter((c) => c.id !== sentTo)];
      });
      await load(cid);
      // Stop pressed before the job existed: cancel it now instead of waiting for an answer.
      if (stopping.current) return void (await cancel(job.id, cid));
      await poll(job.id, cid);
    } catch (e) {
      if (alive.current) {
        setError((e as Error).message);
        pending.current = false;
        setPhase("idle");
      }
    }
  }
  function select(id: number) {
    if (pending.current) return;
    setError("");
    setDiagnostics([]);
    setJobId(null);
    setThinking(null);
    void (async () => {
      await load(id);
      const h = await request<History>(
        `/staff/assistant/conversations/${id}/messages`,
      );
      if ((h.pending_job_id || h.latest_job_id) && alive.current) {
        pending.current = true;
        setPhase("typing");
        void poll((h.pending_job_id || h.latest_job_id)!, id);
      }
    })().catch((e) => setError(e.message));
  }
  /** Replace one card after the server confirms or dismisses it. */
  function updateAction(action: AssistantAction) {
    setMessages((items) => items.map((message) => message.actions?.some((a) => a.id === action.id)
      ? { ...message, actions: message.actions.map((a) => (a.id === action.id ? action : a)) }
      : message));
  }
  function stop() {
    if (!pending.current || stopping.current) return;
    stopping.current = true;
    if (timer.current) clearTimeout(timer.current);
    if (active.current) void cancel(active.current.job, active.current.cid);
  }
  function clear() {
    if (pending.current) return;
    setDiagnostics([]);
    setJobId(null);
    setConversation(null);
    setMessages([]);
    setError("");
    ticket.current = null;
  }
  return {
    messages,
    phase,
    send,
    stop,
    clear,
    conversations,
    conversation,
    select,
    error,
    diagnostics,
    jobId,
    thinking,
    updateAction,
  };
}
