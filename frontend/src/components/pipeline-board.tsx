"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState, type ReactNode } from "react";
import { DndContext, DragOverlay, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent, type DragStartEvent } from "@dnd-kit/core";
import { CalendarClock, ChevronDown } from "lucide-react";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { RecommendationBadge, muted } from "@/components/candidate-profile";
import { cn } from "@/components/ui/styles";
import { reviewHref, yearsText } from "@/lib/candidates";
import { OUTCOME_STAGES, STAGES, targets, type PipelineCard, type Stage } from "@/lib/pipeline";

/* The pipeline board (design 3): headers deepen in purple as candidates move forward, and cards carry the detail
 * staff decide on. Drag a card to a lit column, or use its menu (keyboard friendly) to move it. */

const TINT: Record<Stage, string> = {
  uploaded: "bg-[#eceaf1] text-slate-700 dark:bg-[#2a2733] dark:text-[#d9d4e2]",
  screened: "bg-[#e4ddfb] text-[#43289e] dark:bg-[#2c2450] dark:text-[#cfc3ff]",
  shortlisted: "bg-[#d6cbff] text-[#3a2391] dark:bg-[#382c6b] dark:text-[#ddd3ff]",
  scheduled: "bg-[#c4b4ff] text-[#2d1a78] dark:bg-[#4a3a8c] dark:text-[#efeaff]",
  interviewed: "bg-[#3a2391] text-white dark:bg-[#6d4ae0] dark:text-white",
  on_hold: "", rejected: "",
};
const LABEL: Record<Stage, string> = Object.fromEntries([...STAGES, ...OUTCOME_STAGES].map(s => [s.key, s.label])) as Record<Stage, string>;
const HINT: Partial<Record<Stage, string>> = { shortlisted: "Drop to shortlist", scheduled: "Drop to schedule an interview", on_hold: "Drop to put on hold", rejected: "Drop to reject" };
const VERDICT: Record<string, string> = {
  "Strong yes": "bg-[#e3f6ec] text-[#146c47] dark:bg-[#123828] dark:text-[#8be3b6]", Yes: "bg-[#e3f6ec] text-[#146c47] dark:bg-[#123828] dark:text-[#8be3b6]",
  Mixed: "bg-[#fff4e0] text-[#8a5300] dark:bg-[#33270f] dark:text-[#f3d58e]",
  No: "bg-[#fdecec] text-[#a1302b] dark:bg-[#3a1715] dark:text-[#f3a29c]", "Strong no": "bg-[#fdecec] text-[#a1302b] dark:bg-[#3a1715] dark:text-[#f3a29c]",
};
const pill = "inline-flex items-center whitespace-nowrap rounded-full px-2 py-0.5 text-[11px] font-semibold";
const quiet = "bg-slate-100 text-slate-600 dark:bg-white/[0.07] dark:text-[#cfc7d6]";

function ScoreBar({ score }: { score: number }) {
  return <span className="flex shrink-0 items-center gap-2" title={`Screening score ${score} / 100`}>
    <span className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-100 dark:bg-white/10"><span className="block h-full rounded-full bg-[#6d4ae0] dark:bg-[#a594ff]" style={{ width: `${Math.max(0, Math.min(100, score))}%` }} /></span>
    <span className="text-xs font-semibold tabular-nums text-slate-800 dark:text-[#ece8f3]">{score}</span>
  </span>;
}

/** What a card shows; the same body is used for the card being dragged. */
function CardBody({ card, menu }: { card: PipelineCard; menu?: ReactNode }) {
  const role = card.role ? [card.role.title, card.role.employer].filter(Boolean).join(" · ") : "";
  const right = card.verdict ? <span className={cn(pill, VERDICT[card.verdict])}>Panel: {card.verdict}</span>
    : card.interview ? <span className="flex items-center gap-1 text-[11px] font-semibold text-[#5532c9] dark:text-[#c9bcff]"><CalendarClock aria-hidden className="size-3.5" />{card.interview}</span>
    : card.stage === "screened" ? <RecommendationBadge value={card.recommendation} /> : null;
  return <>
    <div className="flex items-start justify-between gap-2">
      <div className="min-w-0">
        <Link href={reviewHref(card)} onPointerDown={e => e.stopPropagation()} className="block truncate text-[13.5px] font-semibold text-slate-900 hover:underline dark:text-white">{card.name}</Link>
        <p className={cn("truncate text-[11.5px]", muted)}>{card.vacancy}</p>
      </div>
      {menu}
    </div>
    {role && <p className="mt-1 truncate text-xs text-slate-600 dark:text-[#cfc7d6]">{role}</p>}
    {(card.level || card.years != null || card.tests.length > 0) && <div className="mt-2.5 flex flex-wrap gap-1">
      {card.level && <span className={cn(pill, quiet)}>{card.level}</span>}
      {card.years != null && <span className={cn(pill, quiet)}>{yearsText(card.years)} yrs</span>}
      {card.tests.map(test => <span key={test} className={cn(pill, "bg-[#efeaff] text-[#5532c9] dark:bg-[#2c2350] dark:text-[#c9bcff]")}>{test} done</span>)}
    </div>}
    {(card.score != null || right) && <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 border-t border-slate-100 pt-2.5 dark:border-white/[0.07]">
      {card.score != null ? <ScoreBar score={card.score} /> : <span className={cn("text-[11px]", muted)}>No score yet</span>}
      {right}
    </div>}
  </>;
}

const cardShell = "rounded-2xl border border-slate-200/80 bg-white p-3 dark:border-white/10 dark:bg-[#1d1b22]";

function Card({ card, busy, onMove }: { card: PipelineCard; busy: boolean; onMove: (card: PipelineCard, to: Stage) => void }) {
  const router = useRouter();
  const moves = targets(card);
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: card.application_id, data: card, disabled: busy || moves.length === 0 });
  const actions: MenuAction[] = [
    { label: "Open review", onSelect: () => router.push(reviewHref(card)) },
    ...moves.map((to, i) => ({ label: `Move to ${LABEL[to]}`, onSelect: () => onMove(card, to), tone: to === "rejected" ? "danger" as const : undefined, separatorBefore: i === 0 })),
  ];
  return <div ref={setNodeRef} {...listeners} {...attributes} tabIndex={-1} aria-roledescription={moves.length ? "Draggable card" : undefined}
    className={cn(cardShell, "transition", moves.length && !busy ? "cursor-grab active:cursor-grabbing hover:border-[#cbbcff] dark:hover:border-[#a594ff]/40" : "cursor-default", (isDragging || busy) && "opacity-40")}>
    <CardBody card={card} menu={<span onPointerDown={e => e.stopPropagation()}><ActionMenu label={`Actions for ${card.name}`} actions={actions} /></span>} />
  </div>;
}

function DropSlot({ stage }: { stage: Stage }) {
  return <div className="rounded-2xl border-2 border-dashed border-[#b9a6ff] bg-[#f6f3ff] p-3 text-center text-xs font-semibold text-[#5532c9] dark:border-[#a594ff]/50 dark:bg-[#a594ff]/10 dark:text-[#cfc3ff]">
    {HINT[stage]}{stage === "scheduled" && <><br /><span className="font-normal text-[#7a66c9] dark:text-[#b4a6e8]">The scheduling form opens</span></>}
  </div>;
}

function Column({ stage, cards, dragging, busy, onMove }: { stage: Stage; cards: PipelineCard[]; dragging: PipelineCard | null; busy: number | null; onMove: (card: PipelineCard, to: Stage) => void }) {
  const allowed = !!dragging && targets(dragging).includes(stage);
  const { setNodeRef, isOver } = useDroppable({ id: stage, disabled: !allowed });
  const faded = !!dragging && !allowed && dragging.stage !== stage;
  return <section aria-label={LABEL[stage]} className={cn("flex min-w-0 flex-col overflow-hidden rounded-[1.4rem] bg-white ring-1 ring-slate-200/70 transition dark:bg-[#18161d] dark:ring-white/10", faded && "opacity-45", isOver && "ring-2 ring-[#9b85f5]")}>
    <header className={cn("flex items-center justify-between px-4 py-3", TINT[stage])}>
      <h2 className="text-[13px] font-semibold">{LABEL[stage]}</h2><span className="text-xs font-semibold tabular-nums opacity-80">{cards.length}</span>
    </header>
    <div ref={setNodeRef} className={cn("flex min-h-[32rem] flex-1 flex-col gap-2.5 p-2.5", allowed && "bg-[#faf8ff] dark:bg-[#a594ff]/[0.04]")}>
      {cards.map(card => <Card key={card.application_id} card={card} busy={busy === card.application_id} onMove={onMove} />)}
      {allowed && <DropSlot stage={stage} />}
      {cards.length === 0 && !allowed && <p className={cn("px-2 py-6 text-center text-xs", muted)}>No one here</p>}
    </div>
  </section>;
}

/** On hold and Rejected share the last column; Rejected stays folded until opened. */
function OutcomeColumn({ cards, dragging, busy, onMove }: { cards: Record<"on_hold" | "rejected", PipelineCard[]>; dragging: PipelineCard | null; busy: number | null; onMove: (card: PipelineCard, to: Stage) => void }) {
  const [showRejected, setShowRejected] = useState(false);
  const faded = !!dragging && !targets(dragging).some(t => t === "on_hold" || t === "rejected") && !["on_hold", "rejected"].includes(dragging.stage);
  return <section aria-label="Not moving forward" className={cn("flex min-w-0 flex-col overflow-hidden rounded-[1.4rem] bg-white ring-1 ring-slate-200/70 transition dark:bg-[#18161d] dark:ring-white/10", faded && "opacity-45")}>
    <header className="flex items-center justify-between bg-slate-100 px-4 py-3 text-slate-600 dark:bg-[#26232c] dark:text-[#a99fc0]">
      <h2 className="text-[13px] font-semibold">Not moving forward</h2><span className="text-xs font-semibold tabular-nums opacity-80">{cards.on_hold.length + cards.rejected.length}</span>
    </header>
    <div className="flex flex-1 flex-col gap-3 p-2.5">
      <OutcomeGroup stage="on_hold" cards={cards.on_hold} open dragging={dragging} busy={busy} onMove={onMove} />
      <OutcomeGroup stage="rejected" cards={cards.rejected} open={showRejected} onToggle={() => setShowRejected(v => !v)} dragging={dragging} busy={busy} onMove={onMove} />
    </div>
  </section>;
}

function OutcomeGroup({ stage, cards, open, onToggle, dragging, busy, onMove }: { stage: "on_hold" | "rejected"; cards: PipelineCard[]; open: boolean; onToggle?: () => void; dragging: PipelineCard | null; busy: number | null; onMove: (card: PipelineCard, to: Stage) => void }) {
  const allowed = !!dragging && targets(dragging).includes(stage);
  const { setNodeRef, isOver } = useDroppable({ id: stage, disabled: !allowed });
  return <div ref={setNodeRef} className={cn("flex flex-col gap-2 rounded-2xl p-1 transition", allowed && "bg-[#faf8ff] dark:bg-[#a594ff]/[0.04]", isOver && "ring-2 ring-[#9b85f5]")}>
    <button type="button" onClick={onToggle} disabled={!onToggle} className="flex items-center justify-between px-1.5 pt-0.5 text-left text-xs font-semibold text-slate-600 enabled:hover:text-slate-900 dark:text-[#cfc7d6] dark:enabled:hover:text-white">
      <span>{LABEL[stage]} <span className={cn("font-normal tabular-nums", muted)}>{cards.length}</span></span>
      {onToggle && cards.length > 0 && <ChevronDown aria-hidden className={cn("size-3.5 transition-transform", open && "rotate-180")} />}
    </button>
    {open && cards.map(card => <Card key={card.application_id} card={card} busy={busy === card.application_id} onMove={onMove} />)}
    {allowed && <DropSlot stage={stage} />}
  </div>;
}

export function PipelineBoard({ items, busy, onMove }: { items: PipelineCard[]; busy: number | null; onMove: (card: PipelineCard, to: Stage) => void }) {
  const [dragging, setDragging] = useState<PipelineCard | null>(null);
  const id = useId(); // a stable id keeps the drag hints the same on the server and in the browser
  // A small move starts a drag, so clicks on the name and the menu still work.
  const sensors = useSensors(useSensor(PointerSensor, { activationConstraint: { distance: 6 } }));
  const by = (stage: Stage) => items.filter(card => card.stage === stage);
  function start(event: DragStartEvent) { setDragging((event.active.data.current as PipelineCard | undefined) ?? null); }
  function end(event: DragEndEvent) {
    const card = event.active.data.current as PipelineCard | undefined;
    const to = event.over?.id as Stage | undefined;
    setDragging(null);
    if (card && to && to !== card.stage && targets(card).includes(to)) onMove(card, to);
  }
  return <DndContext id={id} sensors={sensors} onDragStart={start} onDragEnd={end} onDragCancel={() => setDragging(null)}>
    <div className="overflow-x-auto pb-2">
      <div className="grid min-w-[86rem] grid-cols-6 gap-3">
        {STAGES.map(s => <Column key={s.key} stage={s.key} cards={by(s.key)} dragging={dragging} busy={busy} onMove={onMove} />)}
        <OutcomeColumn cards={{ on_hold: by("on_hold"), rejected: by("rejected") }} dragging={dragging} busy={busy} onMove={onMove} />
      </div>
    </div>
    <DragOverlay dropAnimation={null}>
      {dragging && <div className={cn(cardShell, "w-[15rem] -rotate-2 cursor-grabbing shadow-[0_30px_50px_-18px_rgb(60_30_140/0.5)] ring-2 ring-[#9b85f5]")}><CardBody card={dragging} /></div>}
    </DragOverlay>
  </DndContext>;
}
