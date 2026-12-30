"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useId, useState, type ReactNode } from "react";
import { DndContext, DragOverlay, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent, type DragStartEvent } from "@dnd-kit/core";
import { CalendarClock, ChevronDown, ChevronRight } from "lucide-react";
import { ActionMenu, type MenuAction } from "@/components/ui/menu";
import { RecommendationBadge, muted } from "@/components/candidate-profile";
import { Badge, type BadgeTone } from "@/components/ui/feedback";
import { cn } from "@/components/ui/styles";
import { reviewHref, yearsText } from "@/lib/candidates";
import { OFFER_STATUS } from "@/lib/offers";
import { OUTCOME_STAGES, STAGES, targets, type PipelineCard, type Stage } from "@/lib/pipeline";

/* The pipeline board (design 3): headers deepen in purple as candidates move forward, and cards carry the detail
 * staff decide on. Drag a card to a lit column, or use its menu (keyboard friendly) to move it. */

const TINT: Record<Stage, string> = {
  uploaded: "bg-[#eceaf1] text-slate-700 dark:bg-[#2a2733] dark:text-slate-700",
  screened: "bg-[#e4ddfb] text-[#43289e] dark:bg-[#2c2450] dark:text-[#cfc3ff]",
  shortlisted: "bg-[#d6cbff] text-[#3a2391] dark:bg-[#382c6b] dark:text-[#ddd3ff]",
  scheduled: "bg-[#c4b4ff] text-[#2d1a78] dark:bg-[#4a3a8c] dark:text-[#efeaff]",
  interviewed: "bg-[#3a2391] text-white dark:bg-[#6d4ae0] dark:text-white",
  // The final lanes: green offer (deeper green once hired), yellow hold, red reject.
  offer: "bg-[#1f9d63] text-slate-950 dark:bg-[#1d7a51] dark:text-white",
  hired: "bg-[#0e6b43] text-white dark:bg-[#0f5134] dark:text-[#e3f6ec]",
  on_hold: "bg-[#f6c453] text-[#5c3d00] dark:bg-[#9a6d12] dark:text-[#fff3d6]",
  rejected: "bg-[#d9534f] text-slate-950 dark:bg-[#a33f3b] dark:text-white",
};
const LABEL: Record<Stage, string> = Object.fromEntries([...STAGES, ...OUTCOME_STAGES].map(s => [s.key, s.label])) as Record<Stage, string>;
const HINT: Partial<Record<Stage, string>> = { shortlisted: "Drop to shortlist", scheduled: "Drop to schedule an interview", offer: "Drop to make an offer", hired: "Drop when the offer is accepted", on_hold: "Drop to put on hold", rejected: "Drop to reject" };
const VERDICT: Record<string, BadgeTone> = {
  "Strong yes": "success", Yes: "success",
  Mixed: "warning",
  No: "danger", "Strong no": "danger",
};
const STEP: Record<NonNullable<PipelineCard["next_step"]>, [string, BadgeTone]> = {
  decide: ["Decision to make", "warning"],
  next_round: ["Next round to book", "brand"],
  offer: ["Offer", "success"],
};

/** Where the card's offer stands, on the lanes where it matters. */
function offerBadge(card: PipelineCard): [string, BadgeTone] | null {
  const o = card.offer;
  if (card.stage === "offer") {
    if (!o) return ["Offer to prepare", "brand"];
    if (o.status === "draft") return [OFFER_STATUS.draft, "neutral"];
    if (o.status === "sent") return o.overdue ? [`Reply overdue · ${o.reply_by}`, "warning"]
      : [o.reply_by ? `Offer sent · reply by ${o.reply_by}` : OFFER_STATUS.sent, "success"];
  }
  if (card.stage === "hired" && o?.status === "accepted") return [OFFER_STATUS.accepted, "success"];
  if (card.stage === "rejected" && o?.status === "declined") return [OFFER_STATUS.declined, "danger"];
  return null;
}

function ScoreBar({ score }: { score: number }) {
  return <span className="flex shrink-0 items-center gap-2" title={`Screening score ${score} / 100`}>
    <span className="h-1.5 w-16 overflow-hidden rounded-full bg-slate-100 dark:bg-white/10"><span className="block h-full rounded-full bg-[#6d4ae0] dark:bg-[#a594ff]" style={{ width: `${Math.max(0, Math.min(100, score))}%` }} /></span>
    <span className="text-xs font-semibold tabular-nums text-slate-800 dark:text-slate-800">{score}</span>
  </span>;
}

/** What a card shows; the same body is used for the card being dragged. */
function CardBody({ card, menu }: { card: PipelineCard; menu?: ReactNode }) {
  const role = card.role ? [card.role.title, card.role.employer].filter(Boolean).join(" · ") : "";
  const right = card.verdict ? <Badge tone={VERDICT[card.verdict]} title="Overall recommendation from the panel's feedback">Recommended: {card.verdict}</Badge>
    : card.interview ? <span className="flex items-center gap-1 text-[11px] font-semibold text-[#5532c9] dark:text-[#c9bcff]"><CalendarClock aria-hidden className="size-3.5" />{card.interview}</span>
    : card.stage === "screened" ? <RecommendationBadge value={card.recommendation} /> : null;
  const badge = offerBadge(card);
  return <>
    <div className="flex items-start justify-between gap-2">
      <div className="min-w-0">
        <Link href={nameHref(card)} onPointerDown={e => e.stopPropagation()} className="block truncate text-[13.5px] font-semibold text-slate-900 hover:underline dark:text-white">{card.name}</Link>
        <p className={cn("truncate text-[11.5px]", muted)}>{card.vacancy}</p>
      </div>
      {menu}
    </div>
    {role && <p className="mt-1 truncate text-xs text-slate-600 dark:text-slate-600">{role}</p>}
    {(card.level || card.years != null || card.tests.length > 0) && <div className="mt-2.5 flex flex-wrap gap-1">
      {card.level && <Badge tone="brand">{card.level}</Badge>}
      {card.years != null && <Badge>{yearsText(card.years)} yrs</Badge>}
      {card.tests.map(test => <Badge key={test} tone="brand">{test} done</Badge>)}
    </div>}
    {(card.score != null || right) && <div className="mt-2.5 flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 border-t border-slate-100 pt-2.5 dark:border-white/[0.07]">
      {card.score != null ? <ScoreBar score={card.score} /> : <span className={cn("text-[11px]", muted)}>No score yet</span>}
      {right}
    </div>}
    {card.next_step && card.stage === "interviewed" && <p className="mt-2"><Badge tone={STEP[card.next_step][1]}>{STEP[card.next_step][0]}</Badge></p>}
    {badge && <p className="mt-2"><Badge tone={badge[1]} className="whitespace-normal">{badge[0]}</Badge></p>}
  </>;
}

/** The name opens the review; once interviews have started, it opens straight at the interview card there. */
function nameHref(card: PipelineCard) {
  const atInterview = card.interview_id && ["scheduled", "interviewed", "offer", "hired"].includes(card.stage);
  return atInterview ? `${reviewHref(card)}&interview=${card.interview_id}` : reviewHref(card);
}

const cardShell = "rounded-2xl border border-slate-200/80 bg-white p-3 dark:border-white/10 dark:bg-[#1d1b22]";

type Handlers = { onMove: (card: PipelineCard, to: Stage) => void; onOffer: (card: PipelineCard) => void };

function Card({ card, busy, onMove, onOffer }: { card: PipelineCard; busy: boolean } & Handlers) {
  const router = useRouter();
  const moves = targets(card);
  const { attributes, listeners, setNodeRef, isDragging } = useDraggable({ id: card.application_id, data: card, disabled: busy || moves.length === 0 });
  // Once an interview is booked, the card's work is the interview: its details and prep sheet before it, the panel's
  // feedback and decision after. Feedback only opens once the interview has been held.
  const interview = card.interview_id && ["scheduled", "interviewed", "offer", "hired"].includes(card.stage) ? card.interview_id : null;
  const go = (path: string) => () => router.push(path);
  const opens: MenuAction[] = !interview ? [{ label: "Open review", onSelect: go(reviewHref(card)) }]
    : card.stage === "scheduled" ? [
      { label: "Open interview", onSelect: go(`${reviewHref(card)}&interview=${interview}`) },
      { label: "Open prep sheet", onSelect: go(`/staff/interviews/${interview}/prep`) },
    ] : [
      { label: card.next_step === "decide" ? "Record the decision" : "Open feedback and decision", onSelect: go(`/staff/interviews/${interview}/feedback`) },
      { label: "Open interview", onSelect: go(`${reviewHref(card)}&interview=${interview}`) },
      { label: "Open prep sheet", onSelect: go(`/staff/interviews/${interview}/prep`) },
    ];
  // The offer itself: prepared from the Offer lane, and open to read afterwards (also from Rejected once declined).
  const offer: MenuAction[] = card.stage === "offer" ? [{ label: !card.offer ? "Prepare the offer" : card.offer.status === "draft" ? "Continue the offer" : "Open the offer", onSelect: () => onOffer(card) }]
    : card.offer && card.offer.status !== "draft" ? [{ label: "Open the offer", onSelect: () => onOffer(card) }] : [];
  const actions: MenuAction[] = [
    ...offer,
    ...opens.map((a, i) => ({ ...a, separatorBefore: i === 0 && offer.length > 0 })),
    ...moves.map((to, i) => ({ label: to === "scheduled" && card.stage === "interviewed" ? "Schedule the next round" : to === "offer" ? "Make an offer" : to === "hired" ? "Mark the offer accepted" : `Move to ${LABEL[to]}`, onSelect: () => onMove(card, to), tone: to === "rejected" ? "danger" as const : undefined, separatorBefore: i === 0 })),
  ];
  return <div ref={setNodeRef} {...listeners} {...attributes} tabIndex={-1} aria-roledescription={moves.length ? "Draggable card" : undefined}
    className={cn(cardShell, "transition", moves.length && !busy ? "cursor-grab active:cursor-grabbing hover:border-[#cbbcff] dark:hover:border-[#a594ff]/40" : "cursor-default", (isDragging || busy) && "opacity-40")}>
    <CardBody card={card} menu={<span onPointerDown={e => e.stopPropagation()}><ActionMenu label={`Actions for ${card.name}`} actions={actions} /></span>} />
  </div>;
}

function DropSlot({ stage }: { stage: Stage }) {
  return <div className="rounded-2xl border-2 border-dashed border-[#b9a6ff] bg-[#f6f3ff] p-3 text-center text-xs font-semibold text-[#5532c9] dark:border-[#a594ff]/50 dark:bg-[#a594ff]/10 dark:text-[#cfc3ff]">
    {HINT[stage]}{stage === "scheduled" && <><br /><span className="font-normal text-slate-500">The scheduling form opens</span></>}
  </div>;
}

/** Final lanes lay their cards out in a grid, so a wide lane holds more than one card per row. */
const laneGrid = "grid content-start grid-cols-[repeat(auto-fill,minmax(13.5rem,1fr))]";

/** A stage column. Final lanes (lane) are shorter and gridded; Rejected (foldable) keeps its cards folded until opened. */
function Column({ stage, cards, dragging, busy, onMove, onOffer, lane = false, foldable = false }: { stage: Stage; cards: PipelineCard[]; dragging: PipelineCard | null; busy: number | null; lane?: boolean; foldable?: boolean } & Handlers) {
  const [open, setOpen] = useState(!foldable);
  const allowed = !!dragging && targets(dragging).includes(stage);
  const { setNodeRef, isOver } = useDroppable({ id: stage, disabled: !allowed });
  const faded = !!dragging && !allowed && dragging.stage !== stage;
  const shown = open ? cards : [];
  return <section aria-label={LABEL[stage]} className={cn("flex min-w-0 flex-col overflow-hidden rounded-[1.4rem] bg-white ring-1 ring-slate-200/70 transition dark:bg-[#18161d] dark:ring-white/10", faded && "opacity-45", isOver && "ring-2 ring-[#9b85f5]")}>
    <header className={cn("flex items-center justify-between gap-2 px-4 py-3", TINT[stage])}>
      <h2 className="text-[13px] font-semibold">{LABEL[stage]}</h2>
      <span className="flex items-center gap-2">
        {foldable && cards.length > 0 && <button type="button" onClick={() => setOpen(v => !v)} aria-expanded={open}
          className="inline-flex items-center gap-1 rounded-full px-1.5 text-xs font-semibold opacity-90 outline-none hover:opacity-100 focus-visible:ring-2 focus-visible:ring-white/70">
          {open ? "Hide" : "Show"}<ChevronDown aria-hidden className={cn("size-3.5 transition-transform", open && "rotate-180")} /></button>}
        <span className="text-xs font-semibold tabular-nums">{cards.length}</span>
      </span>
    </header>
    <div ref={setNodeRef} className={cn("flex-1 gap-2.5 p-2.5", lane ? cn(laneGrid, "min-h-[9rem]") : "flex min-h-[26rem] flex-col", allowed && "bg-[#faf8ff] dark:bg-[#a594ff]/[0.04]")}>
      {shown.map(card => <Card key={card.application_id} card={card} busy={busy === card.application_id} onMove={onMove} onOffer={onOffer} />)}
      {allowed && <DropSlot stage={stage} />}
      {!allowed && !shown.length && <p className={cn("col-span-full px-2 py-6 text-center text-xs", muted)}>
        {cards.length ? <button type="button" onClick={() => setOpen(true)} className="font-semibold text-[#5532c9] hover:underline dark:text-[#c9bcff]">Show {cards.length} rejected</button> : "No one here"}</p>}
    </div>
  </section>;
}

/** Curves from the working columns down to the final lanes they can reach: only Interviewed leads to an offer (solid);
 * the screened-to-interviewed stages can be put on hold or rejected (dashed, joining before they split). Column centres
 * sit at 10%..90% across, the four lanes at about 1/8, 3/8, 5/8 and 7/8 (Offer leads on to Hired beside it). */
function FlowCurves() {
  const path = "fill-none [vector-effect:non-scaling-stroke]";
  const dashed = cn(path, "stroke-[#b3a3ee] [stroke-dasharray:6_5] [stroke-width:2] dark:stroke-[#5d4f98]");
  return <svg aria-hidden viewBox="0 0 1000 100" preserveAspectRatio="none" className="block h-[5.5rem] w-full">
    {[300, 500, 700, 900].map(x => <path key={x} d={`M${x} 0 C ${x} 38, 750 30, 750 60`} className={dashed} />)}
    <path d="M750 60 C 750 82, 628 76, 628 100" className={dashed} />
    <path d="M750 60 C 750 82, 878 76, 878 100" className={dashed} />
    <path d="M900 0 C 900 55, 118 45, 118 100" className={cn(path, "stroke-[#7b5cf0] [stroke-width:2.5] dark:stroke-[#a594ff]")} />
  </svg>;
}

/** Offer leads on to Hired once the candidate accepts. */
function OfferArrow() {
  return <div aria-hidden className="flex justify-center self-start pt-2">
    <span className="grid size-7 place-items-center rounded-full bg-[#e3f6ec] text-[#146c47] ring-1 ring-[#bfe8d3] dark:bg-[#123828] dark:text-[#8be3b6] dark:ring-[#1d7a51]/50">
      <ChevronRight className="size-4" strokeWidth={2.5} /></span>
  </div>;
}

export function PipelineBoard({ items, busy, onMove, onOffer }: { items: PipelineCard[]; busy: number | null } & Handlers) {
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
      <div className="min-w-[72rem]">
        <div className="grid grid-cols-5 gap-3">
          {STAGES.map(s => <Column key={s.key} stage={s.key} cards={by(s.key)} dragging={dragging} busy={busy} onMove={onMove} onOffer={onOffer} />)}
        </div>
        <FlowCurves />
        <div className="grid grid-cols-[minmax(0,1fr)_1.75rem_minmax(0,1fr)_minmax(0,1fr)_minmax(0,1fr)] gap-x-1.5 [&>section]:mx-[0.1875rem]">
          <Column stage="offer" cards={by("offer")} dragging={dragging} busy={busy} onMove={onMove} onOffer={onOffer} lane />
          <OfferArrow />
          <Column stage="hired" cards={by("hired")} dragging={dragging} busy={busy} onMove={onMove} onOffer={onOffer} lane />
          <Column stage="on_hold" cards={by("on_hold")} dragging={dragging} busy={busy} onMove={onMove} onOffer={onOffer} lane />
          <Column stage="rejected" cards={by("rejected")} dragging={dragging} busy={busy} onMove={onMove} onOffer={onOffer} lane foldable />
        </div>
      </div>
    </div>
    <DragOverlay dropAnimation={null}>
      {dragging && <div className={cn(cardShell, "w-[15rem] -rotate-2 cursor-grabbing shadow-[0_30px_50px_-18px_rgb(60_30_140/0.5)] ring-2 ring-[#9b85f5]")}><CardBody card={dragging} /></div>}
    </DragOverlay>
  </DndContext>;
}
