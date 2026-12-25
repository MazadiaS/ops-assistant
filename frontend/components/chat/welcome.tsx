"use client";

import { ArrowUpRightIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { FirstSteps } from "@/components/chat/first-steps";
import { Lamp } from "@/components/lamp";
import { useT } from "@/components/language";
import { PERMISSION } from "@/lib/labels";
import { useSession } from "@/lib/session";
import type { AssistantStatus } from "@/types";

/** "Catch me up on …": the person says how it goes on. */
const isBeginning = (suggestion: string) => suggestion.endsWith("…");

/** Where every new conversation begins. */
export function Welcome({
  status,
  onAsk,
  onBegin,
}: {
  status: AssistantStatus | undefined;
  onAsk: (question: string) => void;
  /** Puts the beginning of a sentence into the message field. */
  onBegin: (beginning: string) => void;
}) {
  const t = useT();
  const { me } = useSession();
  const firstName = me.user.full_name.split(" ")[0]!;
  return (
    <div className="grid gap-8 pt-[8vh] pb-6">
      <div className="grid gap-2">
        <h1 className="text-2xl sm:text-[2.125rem]">{t("What do you need, {name}?", { name: firstName })}</h1>
        <p className="max-w-lg text-muted-foreground">
          {t.rich(
            "Ask about clients, tasks and runbooks, or say what should be done. You can also <link>just talk</link>.",
            {
              link: (words) => (
                <Link
                  href="/voice"
                  className="rounded-xs font-semibold text-primary underline-offset-3 hover:underline"
                >
                  {words}
                </Link>
              ),
            },
          )}
        </p>
      </div>
      {status && <ModeNotice state={status.state} />}
      <FirstSteps />
      {status && status.suggestions.length > 0 && status.state !== "not_configured" && (
        <ul className="grid gap-2 sm:grid-cols-2">
          {status.suggestions.map((suggestion) => (
            <li key={suggestion}>
              <button
                type="button"
                onClick={() =>
                  isBeginning(suggestion)
                    ? onBegin(`${suggestion.slice(0, -1).trimEnd()} `)
                    : onAsk(suggestion)
                }
                className="key key-soft group flex h-full w-full items-start justify-between gap-3 rounded-md bg-card px-3.5 py-3 text-left text-sm font-semibold ring-1 ring-border ring-inset hover:bg-accent"
              >
                {suggestion}
                <ArrowUpRightIcon
                  aria-hidden
                  className="mt-0.5 size-4 shrink-0 text-muted-foreground group-hover:text-foreground"
                />
              </button>
            </li>
          ))}
        </ul>
      )}
      {status && <Abilities tools={status.tools} />}
    </div>
  );
}

/** Nobody should take the answers of a script for those of a model. */
export function ModeNotice({
  state,
  example,
}: {
  state: AssistantStatus["state"];
  /** Where no suggestions follow. */
  example?: string;
}) {
  const t = useT();
  const { isAtLeast } = useSession();
  if (state === "ready") return null;
  const strong = (words: ReactNode) => <strong className="text-foreground">{words}</strong>;
  return (
    <p className="rounded-md border border-dashed border-input px-3.5 py-2.5 text-sm text-muted-foreground">
      {state !== "demo"
        ? t.rich("<strong>No language model is connected.</strong> Everything else works.", { strong })
        : example
          ? t.rich(
              "<strong>Demo mode.</strong> A script answers, not a language model. It understands a few sentences such as “{example}”, and really uses the tools.",
              { strong, example },
            )
          : t.rich(
              "<strong>Demo mode.</strong> A script answers, not a language model. It understands a few sentences such as those below, and really uses the tools.",
              { strong },
            )}{" "}
      {isAtLeast("admin") && t("The README says how to connect one.")}
    </p>
  );
}

/** What it may do for this person. The same list decides on the server. */
function Abilities({ tools }: { tools: AssistantStatus["tools"] }) {
  const t = useT();
  const allowed = tools.filter((tool) => tool.permission !== "off");
  return (
    <details className="group text-sm">
      <summary className="w-fit rounded-xs font-semibold text-muted-foreground marker:content-none hover:text-foreground [&::-webkit-details-marker]:hidden">
        <span aria-hidden className="mr-1.5 inline-block transition-transform group-open:rotate-90">
          ›
        </span>
        {t("What it may do for you")}
      </summary>
      <ul className="mt-3 grid gap-x-8 gap-y-1.5 sm:grid-cols-2">
        {allowed.map((tool) => (
          <li key={tool.name} className="flex items-center gap-2">
            <Lamp state={tool.permission === "auto" ? "done" : "wait"} />
            <span>{tool.title}</span>
            <span aria-hidden className="leader" />
            <span className="text-muted-foreground">{t(PERMISSION[tool.permission])}</span>
          </li>
        ))}
      </ul>
    </details>
  );
}
