"use client";

import { motion, useReducedMotion } from "motion/react";
import Link from "next/link";
import type { ReactNode } from "react";
import "./account-access.css";
import { Brand, LogoGlyph } from "@/components/ui/brand";
import { HiringJourney } from "@/components/ui/hiring-journey";
import { EvidenceField, SCAN } from "@/components/ui/evidence-field";
import { Item, Stagger, ease } from "@/components/ui/motion";
import { ThemeToggle } from "@/components/ui/theme-toggle";

export type Highlight = { icon: ReactNode; title: string; text: string };

type Props = {
  theme?: "workspace" | "candidate";
  caption: string;
  eyebrow: string;
  headline: ReactNode;
  lead: string;
  highlights: Highlight[];
  footnote: string;
  children: ReactNode;
};

function AuthStoryPanel({ caption, eyebrow, headline, lead, highlights, footnote }: Omit<Props, "theme" | "children">) {
  const still = useReducedMotion() ?? false;
  // Each feature card catches a band of light just after the field's scan, one after another.
  const echo = (index: number) => ({ delay: SCAN.delay + SCAN.duration * 0.7 + index * 0.28, duration: 1.4, ease: [0.45, 0, 0.25, 1] as const, repeat: Infinity, repeatDelay: SCAN.every - 1.4 });
  return <div className="hidden p-3 lg:block">
      <section aria-label="About WeHire" className="feature-panel relative flex h-full flex-col justify-between overflow-hidden rounded-[2rem] p-12 text-white ring-1 ring-white/10 xl:p-16">
        <div aria-hidden className="grid-fade absolute inset-0" />
        {/* Aurora: two slow glows drifting on long, offset loops. */}
        <motion.div aria-hidden className="absolute -right-24 top-1/4 size-[28rem] rounded-full bg-[var(--color-accent)] opacity-25 blur-3xl dark:hidden"
          animate={still ? undefined : { x: [0, -60, 20, 0], y: [0, 50, -30, 0], scale: [1, 1.12, 0.95, 1] }} transition={{ duration: 26, repeat: Infinity, ease: "easeInOut" }} />
        <motion.div aria-hidden className="story-warm-glow absolute -left-32 bottom-10 size-[24rem] rounded-full bg-[#F6D9C8] opacity-[0.07] blur-3xl"
          animate={still ? undefined : { x: [0, 80, 30, 0], y: [0, -40, 20, 0] }} transition={{ duration: 21, repeat: Infinity, ease: "easeInOut" }} />
        <EvidenceField still={still} className="h-[46%]" />

        <Link href="/" aria-label="WeHire home" className="relative w-fit rounded-xl">
          <motion.span aria-hidden className="absolute -left-3 -top-3 size-[3.75rem] rounded-full bg-[radial-gradient(circle,rgb(139_92_246/0.65),transparent_68%)] blur-md"
            animate={still ? undefined : { opacity: [0.45, 0.9, 0.45], scale: [0.92, 1.08, 0.92] }} transition={{ duration: 5, repeat: Infinity, ease: "easeInOut" }} />
          <Brand inverted caption={caption} className="relative" />
        </Link>

        <Stagger className="relative max-w-xl py-12" delay={0.1}>
          <Item><p className="inline-flex items-center gap-2 rounded-full border border-white/15 bg-white/5 px-3 py-1 text-xs font-semibold uppercase tracking-[0.2em] text-white/80 backdrop-blur"><span className="size-1.5 rounded-full bg-white shadow-[0_0_10px_white]" />{eyebrow}</p></Item>
          <Item><h1 className="mt-7 text-[2.6rem] font-semibold leading-[1.08] tracking-[-0.03em] xl:text-[3.2rem]">{headline}</h1></Item>
          <Item><p className="mt-6 max-w-md text-lg leading-relaxed text-white/70">{lead}</p></Item>
            <Item className="mt-10 grid max-w-lg gap-3">
              {highlights.map((highlight, index) => <motion.div
                key={highlight.title}
                initial={{ opacity: 0, x: -18, filter: "blur(6px)" }}
                animate={{ opacity: 1, x: 0, filter: "blur(0px)", transitionEnd: { filter: "none" } }}
                whileHover={{ x: 6, transition: { type: "spring", stiffness: 380, damping: 26 } }}
                transition={{ duration: 0.6, ease, delay: 0.45 + index * 0.12 }}
                className="relative flex items-start gap-4 overflow-hidden rounded-2xl border border-white/10 bg-white/[0.07] p-4 backdrop-blur-md transition-colors hover:bg-white/[0.11]"
              >
                {!still && <motion.span aria-hidden className="pointer-events-none absolute inset-y-0 left-0 w-1/2 -skew-x-12 bg-[linear-gradient(90deg,transparent,rgb(196_181_253/0.16),rgb(255_255_255/0.1),transparent)]"
                  initial={{ x: "-120%" }} animate={{ x: ["-120%", "260%"] }} transition={echo(index)} />}
                <span aria-hidden className="grid size-10 shrink-0 place-items-center rounded-xl bg-white/10 text-white ring-1 ring-white/15 [&_svg]:size-5">{highlight.icon}</span>
                <span><span className="block font-medium text-white">{highlight.title}</span><span className="mt-0.5 block text-sm leading-6 text-white/65">{highlight.text}</span></span>
              </motion.div>)}
            </Item>
        </Stagger>

        <p className="relative text-sm text-white/90 dark:text-slate-400">{footnote}</p>
      </section>
    </div>;
}

/** Shared entry for account holders and new candidates. The two destinations keep their own forms. */
export function AccountShell({ page, caption, eyebrow, headline, lead, highlights, footnote, children }: Omit<Props, "theme"> & { page: "sign-in" | "sign-up" }) {
  return <main data-theme={page === "sign-up" ? "candidate" : undefined} className="account-access-layout grid min-h-dvh text-slate-900 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
    <HiringJourney caption={caption} />
    <div className="account-access-page">
      <header className="flex items-center justify-between gap-3 px-5 py-4 sm:px-9 lg:justify-end">
        <Link href="/" aria-label="WeHire home" className="rounded-xl lg:hidden"><Brand caption={caption} /></Link>
        <ThemeToggle />
      </header>
      <section className="account-access-card" aria-label={caption}>
        <nav aria-label="Account access" className="account-access-switcher">
          <Link href="/sign-in" aria-current={page === "sign-in" ? "page" : undefined}>Sign in</Link>
          <Link href="/sign-up" aria-current={page === "sign-up" ? "page" : undefined}>Join</Link>
        </nav>
        <div aria-hidden className="account-access-seal"><span><LogoGlyph className="size-12" /></span></div>
        {children}
      </section>
      <details className="account-access-about lg:hidden">
        <summary>About {caption}</summary>
        <div className="mt-4 space-y-3 text-sm leading-relaxed">
          <p className="font-medium">{eyebrow}</p>
          <h2 className="text-lg font-semibold text-slate-900">{headline}</h2>
          <p>{lead}</p>
          <ul className="space-y-2">{highlights.map(({ title, text }) => <li key={title}><strong>{title}.</strong> {text}</li>)}</ul>
          <p>{footnote}</p>
        </div>
      </details>
    </div>
  </main>;
}

/** Administrator setup layout: glowing story panel + glass form card. */
export function AuthShell({ theme = "workspace", caption, eyebrow, headline, lead, highlights, footnote, children }: Props) {
  const still = useReducedMotion() ?? false;
  return <main data-theme={theme === "candidate" ? "candidate" : undefined} className="grid min-h-dvh text-slate-900 lg:grid-cols-[minmax(0,1.05fr)_minmax(0,1fr)]">
    <AuthStoryPanel {...{ caption, eyebrow, headline, lead, highlights, footnote }} />

    {/* Form column */}
    <section className="relative flex min-h-dvh flex-col">
      <header className="flex items-center justify-between gap-3 px-5 pt-5 sm:px-8 lg:justify-end">
        <Link href="/sign-in" className="rounded-xl lg:hidden"><Brand caption={caption} /></Link>
        <ThemeToggle />
      </header>
      <div className="flex flex-1 items-center justify-center px-5 py-10 sm:px-8 lg:px-12">
        <div className="w-full max-w-md">
          <motion.div initial={{ opacity: 0, y: 8 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.5, ease }} className="mb-6 lg:hidden">
            <p className="text-xs font-semibold uppercase tracking-[0.18em] text-brand-600">{eyebrow}</p>
            {/* Only one of the two h1s is ever displayed (the other is display:none). */}
            <h1 className="mt-2 text-2xl font-semibold leading-tight tracking-tight text-slate-900">{headline}</h1>
          </motion.div>
          <motion.div
            initial={{ opacity: 0, y: 22, scale: 0.97, filter: "blur(8px)" }}
            animate={{ opacity: 1, y: 0, scale: 1, filter: "blur(0px)", transitionEnd: { filter: "none" } }}
            transition={{ duration: 0.65, ease, delay: 0.05 }}
            className="glass relative rounded-[2rem] p-6 shadow-lift sm:p-9"
          >
            <span aria-hidden className="pointer-events-none absolute inset-x-10 -top-px h-px bg-gradient-to-r from-transparent via-brand-400 to-transparent opacity-70" />
            {/* A point of light travelling along the card's top edge. */}
            {!still && <span aria-hidden className="pointer-events-none absolute inset-x-8 -top-px h-px overflow-hidden">
              <motion.span className="absolute inset-y-0 w-24 bg-[linear-gradient(90deg,transparent,white,transparent)] shadow-[0_0_12px_2px_rgb(167_139_250/0.8)]"
                initial={{ left: "-25%" }} animate={{ left: ["-25%", "110%"] }} transition={{ duration: 2.6, ease: [0.45, 0, 0.25, 1], repeat: Infinity, repeatDelay: 3.4, delay: 1 }} />
            </span>}
            {children}
          </motion.div>
        </div>
      </div>
    </section>
  </main>;
}
