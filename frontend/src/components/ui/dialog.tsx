"use client";

import { X } from "lucide-react";
import { AnimatePresence, motion } from "motion/react";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { buttonClass, cn } from "@/components/ui/styles";

/** Jewel-cut accent tile for the header icon: gradient body, top light, inner edges and a soft accent glow. */
const iconTile = cn(
  "grid size-11 shrink-0 place-items-center rounded-[0.95rem] text-white [&_svg]:size-[1.15rem] [&_svg]:stroke-[1.75]",
  "bg-[radial-gradient(110%_70%_at_28%_0%,rgb(255_255_255/0.34),transparent_58%),linear-gradient(155deg,var(--color-accent)_0%,var(--color-accent-deep)_62%,color-mix(in_oklab,var(--color-accent-deep)_68%,black)_100%)]",
  "shadow-[inset_0_1px_0_rgb(255_255_255/0.35),inset_0_-1px_0_rgb(0_0_0/0.18),0_0_0_1px_color-mix(in_oklab,var(--color-accent-deep)_40%,transparent),0_12px_24px_-12px_var(--color-accent-glow)]",
  "dark:bg-[radial-gradient(110%_70%_at_28%_0%,rgb(255_255_255/0.2),transparent_60%),linear-gradient(155deg,rgb(183_160_252/0.55),rgb(124_92_220/0.32))]",
  "dark:shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_0_0_1px_rgb(196_181_253/0.28),0_12px_26px_-12px_var(--color-accent-glow)]",
);

type DialogProps = {
  open: boolean;
  onClose: () => void;
  title: string;
  description?: ReactNode;
  icon?: ReactNode;
  /** Show the icon as it is (e.g. a full-colour brand logo) instead of on the purple accent tile. */
  plainIcon?: boolean;
  /** When false, Escape, the close button and backdrop clicks are ignored (e.g. while saving). */
  dismissible?: boolean;
  /** lg: wide viewer whose body scrolls inside the dialog (header stays visible).
   * xl: extra wide; the body has no padding and lays out and scrolls its own columns. */
  size?: "sm" | "md" | "lg" | "xl";
  children: ReactNode;
};

/**
 * Modal dialog built on the native <dialog> element (focus trap, Escape and top layer
 * come from the browser) with Motion enter/exit animations.
 */
export function Dialog(props: DialogProps) {
  return <AnimatePresence>{props.open && <DialogSurface {...props} />}</AnimatePresence>;
}

function DialogSurface({ onClose, title, description, icon, plainIcon = false, dismissible = true, size = "md", children }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const descriptionId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    const previous = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    if (!dialog.open) dialog.showModal();
    const root = document.documentElement;
    const overflow = root.style.overflow;
    root.style.overflow = "hidden";
    return () => {
      if (dialog.open) dialog.close();
      root.style.overflow = overflow;
      previous?.focus();
    };
  }, []);

  return <dialog
    ref={ref}
    aria-labelledby={titleId}
    aria-describedby={description ? descriptionId : undefined}
    onCancel={event => { event.preventDefault(); if (dismissible) onClose(); }}
    // React bubbles events through the component tree, so a dialog rendered inside a clickable row
    // would otherwise also trigger that row (e.g. a backdrop click navigating away instead of closing).
    onClick={event => event.stopPropagation()}
    className="fixed inset-0 m-0 h-dvh max-h-none w-full max-w-none overflow-y-auto bg-transparent p-0 text-slate-900"
  >
    <motion.div aria-hidden initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.2 }} onClick={() => { if (dismissible) onClose(); }} className="fixed inset-0 bg-[rgb(12_8_14/0.45)] backdrop-blur-md" />
    <div className="pointer-events-none relative flex min-h-full items-end justify-center p-3 sm:items-center sm:p-6">
      <motion.div
        initial={{ opacity: 0, y: 28, scale: 0.95, filter: "blur(6px)" }}
        animate={{ opacity: 1, y: 0, scale: 1, filter: "blur(0px)", transitionEnd: { filter: "none" } }}
        exit={{ opacity: 0, y: 12, scale: 0.98, transition: { duration: 0.16 } }}
        transition={{ type: "spring", stiffness: 380, damping: 32 }}
        className={cn("glass-solid pointer-events-auto relative w-full rounded-[1.75rem]", size === "sm" ? "max-w-md" : size === "lg" ? "flex max-h-[calc(100dvh-1.5rem)] max-w-3xl flex-col overflow-hidden pb-3 sm:max-h-[min(88dvh,60rem)]" : size === "xl" ? "flex h-[calc(100dvh-1.5rem)] max-w-[92rem] flex-col overflow-hidden sm:h-[min(92dvh,62rem)]" : "max-w-lg")}
      >
        <div className={cn("flex items-start gap-4 px-6 pb-2 pt-6 sm:px-7 sm:pt-7", (size === "lg" || size === "xl") && "shrink-0 border-b border-slate-200/70 pb-4")}>
          {icon && <span aria-hidden className={plainIcon ? "grid size-11 shrink-0 place-items-center" : iconTile}>{icon}</span>}
          <div className="min-w-0 flex-1 pt-0.5">
            <h2 id={titleId} className="text-lg font-semibold tracking-tight text-slate-900">{title}</h2>
            {description && <div id={descriptionId} className="mt-1 break-words text-sm leading-6 text-slate-500">{description}</div>}
          </div>
          <button type="button" disabled={!dismissible} onClick={onClose} aria-label="Close dialog" className="-mr-2 -mt-1 grid size-9 shrink-0 place-items-center rounded-xl text-slate-400 transition hover:bg-slate-100 hover:text-slate-700 disabled:opacity-40">
            <X aria-hidden className="size-5" />
          </button>
        </div>
        <div className={size === "xl" ? "flex min-h-0 flex-1 flex-col" : cn("px-6 pb-6 pt-3 sm:px-7 sm:pb-7", size === "lg" && "relative min-h-0 flex-1 overflow-y-auto overscroll-contain pt-5 pb-3 sm:pb-4 [scrollbar-color:rgb(124_92_220/0.35)_transparent] [scrollbar-width:thin]")}>{children}</div>
      </motion.div>
    </div>
  </dialog>;
}

type ConfirmOptions = { title: string; message: string; confirmLabel?: string; tone?: "danger" | "default"; icon?: ReactNode; plainIcon?: boolean };

/**
 * Promise-based confirmation dialog: `if (!(await confirm({...}))) return;`
 * Replaces window.confirm with an accessible, on-brand dialog while keeping the same safeguard.
 */
export function useConfirm() {
  // `open` is separate from the request so the content stays visible during the exit animation.
  const [state, setState] = useState<{ open: boolean; request?: ConfirmOptions & { resolve: (value: boolean) => void } }>({ open: false });
  const confirm = useCallback((options: ConfirmOptions) => new Promise<boolean>(resolve => setState({ open: true, request: { ...options, resolve } })), []);
  const settle = (value: boolean) => {
    if (!state.open) return;
    state.request?.resolve(value);
    setState(current => ({ ...current, open: false }));
  };
  const request = state.request;
  const element = <Dialog open={state.open} onClose={() => settle(false)} title={request?.title ?? ""} description={request?.message} icon={request?.icon} plainIcon={request?.plainIcon} size="sm">
    <div className="mt-2 flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
      <button type="button" autoFocus onClick={() => settle(false)} className={buttonClass({ variant: "secondary" })}>Cancel</button>
      <button type="button" onClick={() => settle(true)} className={buttonClass({ variant: request?.tone === "danger" ? "danger" : "primary" })}>{request?.confirmLabel ?? "Confirm"}</button>
    </div>
  </Dialog>;
  return [confirm, element] as const;
}

type Choice<T extends string> = { value: T; label: string; variant?: "primary" | "secondary" | "danger" };
type ChoiceOptions<T extends string> = { title: string; message: ReactNode; icon?: ReactNode; cancelLabel?: string; choices: Choice<T>[] };

/**
 * Promise-based dialog with several answers: `const answer = await choose({...})` resolves to the chosen value,
 * or null when it is cancelled (the cancel button, Escape, the close button or a backdrop click).
 */
export function useChoice<T extends string>() {
  const [state, setState] = useState<{ open: boolean; request?: ChoiceOptions<T> & { resolve: (value: T | null) => void } }>({ open: false });
  const choose = useCallback((options: ChoiceOptions<T>) => new Promise<T | null>(resolve => setState({ open: true, request: { ...options, resolve } })), []);
  const settle = (value: T | null) => {
    if (!state.open) return;
    state.request?.resolve(value);
    setState(current => ({ ...current, open: false }));
  };
  const request = state.request;
  const element = <Dialog open={state.open} onClose={() => settle(null)} title={request?.title ?? ""} description={request?.message} icon={request?.icon} size="sm">
    <div className="mt-2 flex flex-col-reverse gap-3 sm:flex-row sm:justify-end">
      <button type="button" autoFocus onClick={() => settle(null)} className={buttonClass({ variant: "ghost" })}>{request?.cancelLabel ?? "Cancel"}</button>
      {request?.choices.map(choice => <button key={choice.value} type="button" onClick={() => settle(choice.value)} className={buttonClass({ variant: choice.variant ?? "secondary" })}>{choice.label}</button>)}
    </div>
  </Dialog>;
  return [choose, element] as const;
}
