"use client";

import { useReducedMotion } from "motion/react";
import { useEffect, useRef, useState } from "react";

/*
 * UI preview only. Replies are fixed sample text chosen by keyword, held in component state
 * and discarded on close or reload. Nothing is sent to a server and no recruitment records
 * are read; every reply says so rather than inventing candidate data.
 */

export type ChatMessage = { id: string; role: "user" | "assistant"; text: string; status: "done" | "streaming" | "stopped" };
export type ChatPhase = "idle" | "typing" | "streaming";

export const MAX_PROMPT = 2000;

export const SUGGESTIONS = [
  { id: "summary", title: "Summarise an application", hint: "Resume and upload highlights", prompt: "Summarise an application for me" },
  { id: "screening", title: "Explain a screening result", hint: "Why it was routed that way", prompt: "Explain a screening result" },
  { id: "pending", title: "What's pending my review?", hint: "Waiting for a staff decision", prompt: "What's pending my review?" },
  { id: "workload", title: "Recruitment workload", hint: "Vacancies and review volume", prompt: "Show my recruitment workload" },
] as const;

const NOTE = "This is a UI preview: the assistant isn't connected yet, so no recruitment records were read.";

const REPLIES: { match: RegExp; text: string }[] = [
  { match: /summar|application|resume|candidate/i, text: `${NOTE}

Once connected, an application summary will be a short brief for the role you choose:
• How the resume lines up with the vacancy's essential requirements
• The screening outcome and the evidence behind it
• Upload status for the resume, DISC and IQ results

Each point will link back to its source so you can verify it.` },
  { match: /screen|score|explain|recommend|route|why/i, text: `${NOTE}

When connected, a screening explanation will walk through:
• Which scorecard criteria were met, partly met or not evidenced
• The resume passages each judgement relied on
• Why the application was routed to its review queue

Explanations describe the recorded result. Hiring decisions stay with staff.` },
  { match: /pending|review|queue|waiting|decision/i, text: `${NOTE}

In the connected version, I'll list applications awaiting your decision, grouped by vacancy and oldest first, with a one-line reason each is in your queue.

Only items you're assigned to will appear.` },
  { match: /workload|capacity|volume|vacanc|stats|week|busy/i, text: `${NOTE}

A connected workload overview will show:
• Open vacancies and how many applications each has
• Reviews completed and still pending this week
• Where screening is waiting on missing uploads

Figures will come from your workspace once the backend is integrated.` },
];

const FALLBACK = `${NOTE}

When it's ready, you'll be able to ask about applications, screening results, pending reviews and recruitment workload. For now, try one of the suggestions to preview how answers will look.`;

export function syntheticReply(prompt: string) {
  return REPLIES.find(reply => reply.match.test(prompt))?.text ?? FALLBACK;
}

const uid = () => (typeof crypto !== "undefined" && "randomUUID" in crypto ? crypto.randomUUID() : `${Date.now()}-${Math.random()}`);

/** Local-only demo conversation: typing delay, then the sample reply streams in word by word. */
export function useDemoConversation() {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [phase, setPhase] = useState<ChatPhase>("idle");
  const timers = useRef<number[]>([]);
  const reduce = useReducedMotion();

  const clearTimers = () => { timers.current.forEach(id => { window.clearTimeout(id); window.clearInterval(id); }); timers.current = []; };
  useEffect(() => () => clearTimers(), []);

  function send(raw: string) {
    const prompt = raw.trim().slice(0, MAX_PROMPT);
    if (!prompt || phase !== "idle") return;
    const reply = syntheticReply(prompt);
    setMessages(list => [...list, { id: uid(), role: "user", text: prompt, status: "done" }]);
    setPhase("typing");
    const id = uid();
    timers.current.push(window.setTimeout(() => {
      if (reduce) {
        setMessages(list => [...list, { id, role: "assistant", text: reply, status: "done" }]);
        setPhase("idle");
        return;
      }
      const words = reply.split(/(\s+)/);
      let shown = 0;
      setMessages(list => [...list, { id, role: "assistant", text: "", status: "streaming" }]);
      setPhase("streaming");
      const interval = window.setInterval(() => {
        shown = Math.min(words.length, shown + 4);
        const done = shown >= words.length;
        setMessages(list => list.map(item => item.id === id ? { ...item, text: words.slice(0, shown).join(""), status: done ? "done" : "streaming" } : item));
        if (done) { window.clearInterval(interval); setPhase("idle"); }
      }, 45);
      timers.current.push(interval);
    }, reduce ? 200 : 850 + Math.round(Math.random() * 450)));
  }

  function stop() {
    clearTimers();
    setMessages(list => list.map(item => item.status === "streaming" ? { ...item, status: "stopped" } : item));
    setPhase("idle");
  }

  function clear() {
    clearTimers();
    setMessages([]);
    setPhase("idle");
  }

  return { messages, phase, send, stop, clear };
}
