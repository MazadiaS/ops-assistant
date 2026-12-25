"use client";

import { ChevronDownIcon } from "lucide-react";
import { motion } from "framer-motion";
import { useId, useState, type ReactNode, type Ref } from "react";

import { Changes, Proposal, PROPOSAL } from "@/components/approval-card";
import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import { AppLink } from "@/components/link-chip";
import { Facts } from "@/components/page";
import { Button } from "@/components/ui/button";
import { VIA } from "@/lib/labels";
import type { Plain, Speak } from "@/lib/speak";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import type { ToolCall } from "@/types";

export const LAMPS: Record<ToolCall["status"], LampState> = {
  pending_approval: "wait",
  running: "busy",
  succeeded: "done",
  failed: "failed",
  declined: "skipped",
  denied: "skipped",
  interrupted: "skipped",
};

export const WORDS: Record<ToolCall["status"], Plain> = {
  pending_approval: "Needs your OK",
  running: "action::Working…",
  succeeded: "action::Done",
  failed: "action::Did not work",
  declined: "action::Declined",
  denied: "action::Not allowed",
  interrupted: "action::Stopped",
};

/** How long something took is only interesting when somebody had to wait for it. The details have it always. */
const WORTH_MENTIONING_MS = 1000;

type Decide = (call: ToolCall, approved: boolean) => void;

/** What the assistant has done for one answer, line by line, like the log of a shift. */
export function RunSheet({
  calls,
  onDecide,
  hint,
  ref,
  children,
}: {
  calls: ToolCall[];
  onDecide?: Decide;
  /** Next to the buttons: how else somebody can decide. */
  hint?: string;
  ref?: Ref<HTMLOListElement>;
  /** What it is putting together right now. */
  children?: ReactNode;
}) {
  const t = useT();
  return (
    <ol ref={ref} aria-label={t("What the assistant did")} className="grid gap-px">
      {calls.map((call) => (
        <li key={call.id}>
          {call.status === "pending_approval" ? (
            <Approval
              call={call}
              onDecide={onDecide}
              hint={hint ?? t("Or write what should be different.")}
            />
          ) : (
            <ToolCallCard call={call} />
          )}
        </li>
      ))}
      {children}
    </ol>
  );
}

/** One action. A closed one is a single line; open, it says everything there is to know about it. */
export function ToolCallCard({ call, isOpen = false }: { call: ToolCall; isOpen?: boolean }) {
  const t = useT();
  const [open, setOpen] = useState(isOpen);
  const id = useId();
  const summary = call.summary ?? t(WORDS[call.status]);
  const isGood = call.status === "succeeded" || call.status === "running";
  return (
    <motion.div initial={{ opacity: 0, y: 3 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.18 }}>
      <button
        type="button"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
        className="group -mx-2 flex w-[calc(100%+1rem)] items-start gap-2.5 rounded-md px-2 py-1.5 text-left text-sm hover:bg-secondary pointer-coarse:py-2.5"
      >
        <Lamp state={LAMPS[call.status]} className="mt-[0.2rem]" />
        <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
          <span className="max-w-full min-w-0 font-semibold wrap-anywhere">{call.label}</span>
          <span aria-hidden className="leader hidden sm:block" />
          <span
            className={cn(
              "max-w-full min-w-0 text-muted-foreground wrap-anywhere",
              !isGood && "text-foreground",
            )}
          >
            <span className="sr-only">: </span>
            {call.status === "running" ? t(WORDS.running) : summary}
          </span>
        </span>
        {(call.duration_ms ?? 0) >= WORTH_MENTIONING_MS && (
          <span className="mt-px shrink-0 font-mono text-xs leading-5 text-muted-foreground tabular-nums">
            {t.took(call.duration_ms!)}
          </span>
        )}
        <ChevronDownIcon
          aria-hidden
          className={cn(
            "mt-0.5 size-4 shrink-0 text-muted-foreground transition-transform",
            open && "rotate-180",
          )}
        />
      </button>
      {open && (
        <div id={id}>
          <Details call={call} />
        </div>
      )}
    </motion.div>
  );
}

function Details({ call }: { call: ToolCall }) {
  const t = useT();
  const time = useTime();
  const given = Object.entries(call.input).filter(([, value]) => value !== null && value !== "");
  return (
    <div className="mt-1 mb-3 ml-6 grid gap-3 border-l-2 border-border pl-4">
      <Facts
        className="sm:grid-cols-2"
        items={[
          [t("Outcome"), call.summary ?? t(WORDS[call.status])],
          [t("Permission"), permissionOf(t, call, time.full)],
          [
            t("Started"),
            call.duration_ms === null
              ? time.full(call.created_at)
              : t("{time}, took {duration}", {
                  time: time.full(call.created_at),
                  duration: t.took(call.duration_ms),
                }),
          ],
          [
            t("Tool"),
            <code key="tool" className="font-mono text-[0.9em]">
              {call.tool_name}
            </code>,
          ],
        ]}
      />
      {call.preview.length > 0 && <Changes facts={call.preview} />}
      {given.length > 0 && (
        <div className="grid gap-1">
          <p className="text-xs text-muted-foreground">{t("What it was given")}</p>
          <dl className="grid gap-1 rounded-md bg-secondary px-3 py-2 font-mono text-[0.8rem]">
            {given.map(([name, value]) => (
              <div key={name} className="flex gap-2">
                <dt className="shrink-0 text-muted-foreground">{name}</dt>
                <dd className="min-w-0 whitespace-pre-wrap wrap-anywhere">
                  {typeof value === "string" ? value : JSON.stringify(value)}
                </dd>
              </div>
            ))}
          </dl>
        </div>
      )}
      {call.links.length > 0 && (
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-sm">
          {call.links.map((link) => (
            <AppLink key={link.href} href={link.href}>
              {link.label}
            </AppLink>
          ))}
        </p>
      )}
    </div>
  );
}

function permissionOf(t: Speak, call: ToolCall, format: (moment: string) => string): string {
  if (call.decided_at) {
    const time = format(call.decided_at);
    const via = t(VIA[call.decided_via ?? "app"]);
    return call.status === "declined"
      ? t("Declined {via}, {time}", { via, time })
      : t("Approved {via}, {time}", { via, time });
  }
  if (call.status === "denied") return t("This role may not do this");
  return call.permission === "auto" ? t("Allowed without asking") : t("permission::Asks first");
}

/** The card that asks for an OK, for moving the focus there. */
export const cardOf = (call: ToolCall) => `approval-${call.id}`;

/** The assistant has stopped here. Nothing happens until the person has decided. */
function Approval({ call, onDecide, hint }: { call: ToolCall; onDecide?: Decide; hint: string }) {
  const t = useT();
  const id = useId();
  return (
    <motion.section
      id={cardOf(call)}
      // For somebody who has just answered the card above it.
      tabIndex={-1}
      aria-labelledby={id}
      initial={{ opacity: 0, y: 6 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ duration: 0.2 }}
      className={cn(PROPOSAL, "my-2")}
    >
      <Proposal
        titleId={id}
        words={t(WORDS.pending_approval)}
        title={call.label}
        reason={call.approval_reason}
        facts={call.preview}
      >
        {onDecide && (
          <>
            <Button variant="wait" onClick={() => onDecide(call, true)}>
              {t("Approve")}
            </Button>
            <Button variant="outline" onClick={() => onDecide(call, false)}>
              {t("Decline")}
            </Button>
            <p className="ml-auto text-xs text-muted-foreground max-sm:hidden">{hint}</p>
          </>
        )}
      </Proposal>
    </motion.section>
  );
}

/** The assistant is still putting this action together. */
export function Preparing({ title }: { title: string }) {
  return (
    <li className="flex items-center gap-2.5 py-1.5 text-sm text-muted-foreground">
      <Lamp state="busy" />
      {title}…
    </li>
  );
}
