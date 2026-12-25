"use client";

import { PlusIcon } from "lucide-react";
import Link from "next/link";

import { ConversationMenu, ConversationSigns } from "@/components/conversation-list";
import { Filter, FilterRow, SearchField } from "@/components/filters";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet } from "@/components/page";
import { Pager } from "@/components/pager";
import { Button } from "@/components/ui/button";
import { useFilters } from "@/lib/filters";
import { hasFailed, useConversations } from "@/lib/queries";
import { useTime } from "@/lib/time";
import { groupBy } from "@/lib/utils";
import type { Conversation } from "@/types";

const LIMIT = 50;

export function HistoryPage() {
  const t = useT();
  const { values, set, offset, goTo, isFiltered } = useFilters(["q", "channel"]);
  const time = useTime();
  const conversations = useConversations({
    q: values.q,
    channel: (values.channel || undefined) as "chat" | "voice" | undefined,
    limit: LIMIT,
    offset,
  });
  const headingOf = (one: Conversation) =>
    one.pinned ? t("Pinned") : time.heading(time.dayOf(one.last_message_at));

  return (
    <Page>
      <PageHeader
        title={t("Your conversations")}
        description={t("Written and spoken ones. Administrators can read them too, and that is logged.")}
        actions={
          <Button asChild>
            <Link href="/chat">
              <PlusIcon /> {t("New chat")}
            </Link>
          </Button>
        }
      />
      <FilterRow>
        <SearchField
          label={t("Search in titles and messages")}
          value={values.q}
          onChange={(q) => set({ q })}
        />
        <Filter
          label={t("How it began")}
          any={t("Written and spoken")}
          value={values.channel}
          onChange={(channel) => set({ channel })}
          options={[
            { value: "chat", label: t("Written") },
            { value: "voice", label: t("Spoken") },
          ]}
        />
      </FilterRow>
      <Sheet>
        {hasFailed(conversations) ? (
          <Problem error={conversations.error} retry={() => void conversations.refetch()} />
        ) : !conversations.data ? (
          <Loading rows={8} />
        ) : conversations.data.total === 0 ? (
          <Empty title={isFiltered ? t("No conversation fits") : t("No conversations yet")} />
        ) : (
          <>
            {groupBy(conversations.data.items, headingOf).map(([heading, list]) => (
              <section key={heading}>
                <h2 className="border-b bg-secondary/60 px-4 py-1.5 text-xs font-semibold tracking-normal text-muted-foreground">
                  {heading}
                </h2>
                <ul>
                  {list.map((conversation) => (
                    <li
                      key={conversation.id}
                      className="relative flex items-center gap-2 border-b py-1 pr-2 pl-4 hover:bg-secondary/60"
                    >
                      <Link
                        href={`/chat/${conversation.id}`}
                        className="min-w-0 truncate py-1.5 text-sm font-semibold after:absolute after:inset-0"
                      >
                        {conversation.title}
                      </Link>
                      <ConversationSigns conversation={conversation} />
                      <span className="ml-auto shrink-0 text-xs text-muted-foreground tabular-nums">
                        {conversation.pinned
                          ? time.ago(conversation.last_message_at)
                          : time.clock(conversation.last_message_at)}
                      </span>
                      <ConversationMenu conversation={conversation} className="relative z-10" />
                    </li>
                  ))}
                </ul>
              </section>
            ))}
            <Pager total={conversations.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
          </>
        )}
      </Sheet>
    </Page>
  );
}
