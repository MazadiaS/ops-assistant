"use client";

import { ScrollTextIcon, ThumbsDownIcon, ThumbsUpIcon } from "lucide-react";
import Link from "next/link";

import { Answer, Question } from "@/components/chat/messages";
import { turnsOf } from "@/components/chat/turns";
import { useT } from "@/components/language";
import { Loading, Page, PageHeader, Problem } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useAnyConversation } from "@/lib/admin";
import { hasFailed } from "@/lib/queries";
import { useTime } from "@/lib/time";
import { useTitle } from "@/lib/title";
import type { AdminMessage } from "@/types";

export function AdminConversationPage({ id }: { id: string }) {
  const t = useT();
  const conversation = useAnyConversation(id);
  const time = useTime();
  const back = { href: "/admin/conversations", label: t("Conversations") };
  useTitle(conversation.data?.title);
  if (hasFailed(conversation))
    return (
      <Page>
        <PageHeader title={t("Conversation")} back={back} />
        <Problem error={conversation.error} retry={() => void conversation.refetch()} />
      </Page>
    );
  if (!conversation.data) return <Loading className="mx-auto max-w-3xl pt-10" />;
  const { title, user, created_at, messages, question_count, cost_micros, channel } = conversation.data;
  return (
    <Page className="max-w-3xl">
      <PageHeader
        back={back}
        title={title}
        description={
          <>
            {user.full_name}, {channel === "voice" ? t("conversation::spoken") : t("conversation::written")},{" "}
            {time.full(created_at)}. {t("{count} question | {count} questions", { count: question_count })},{" "}
            {t.money(cost_micros)}.
          </>
        }
        actions={
          <Button asChild variant="outline">
            <Link href={`/admin/audit?conversation=${id}`}>
              <ScrollTextIcon /> {t("Audit log")}
            </Link>
          </Button>
        }
      />
      <ol className="grid gap-8 pt-2">
        {turnsOf(messages).map((turn) => (
          <li key={turn.key} className="grid gap-4">
            {turn.question && <Question message={turn.question} />}
            {turn.steps.length > 0 && <Answer turn={turn} footer={<Behind steps={turn.steps} />} />}
          </li>
        ))}
      </ol>
    </Page>
  );
}

/** How an answer came about: the model, the version, the time it took, the cost, and what the person thought of it. */
function Behind({ steps }: { steps: AdminMessage[] }) {
  const t = useT();
  const last = steps.at(-1)!;
  const cost = steps.reduce((sum, { cost_micros }) => sum + cost_micros, 0);
  const tokens = steps.reduce(
    (sum, { usage }) =>
      sum + Number(usage?.input ?? 0) + Number(usage?.cache_read ?? 0) + Number(usage?.cache_write ?? 0),
    0,
  );
  const { run_ms, first_text_ms, first_audio_ms } = last.timings as Record<string, number | undefined>;
  const facts = [
    last.model,
    last.config_version !== null &&
      (last.config_version === 0
        ? t("built-in version")
        : t("version {number}", { number: last.config_version })),
    first_text_ms !== undefined && t("first word after {time}", { time: t.took(first_text_ms) }),
    first_audio_ms !== undefined && t("first sound after {time}", { time: t.took(first_audio_ms) }),
    run_ms !== undefined && t("finished after {time}", { time: t.took(run_ms) }),
    steps.length > 1 && t("{count} step | {count} steps", { count: steps.length }),
    tokens > 0 && t("{number} tokens read", { number: t.compact(tokens) }),
    t.money(cost),
  ].filter(Boolean);
  return (
    <div className="grid gap-2">
      <p className="border-t pt-2 text-xs text-muted-foreground">{facts.join(" · ")}</p>
      {last.rating !== null && (
        <p className="flex items-start gap-2 text-sm">
          {last.rating > 0 ? (
            <>
              <ThumbsUpIcon aria-hidden className="mt-0.5 size-4 text-primary" /> {t("This helped")}
            </>
          ) : (
            <>
              <ThumbsDownIcon aria-hidden className="mt-0.5 size-4 shrink-0 text-destructive" />
              <span>
                <strong>{t("Did not help")}</strong>
                {last.rating_note && `: ${last.rating_note}`}
              </span>
            </>
          )}
        </p>
      )}
    </div>
  );
}
