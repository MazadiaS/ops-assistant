"use client";

import { ThumbsDownIcon } from "lucide-react";
import Link from "next/link";

import { Filter, FilterRow, SearchField } from "@/components/filters";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet } from "@/components/page";
import { Pager } from "@/components/pager";
import { PersonName } from "@/components/person";
import { Button } from "@/components/ui/button";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useAllConversations, usePeople, useToolMatrix } from "@/lib/admin";
import { useFilters } from "@/lib/filters";
import { hasFailed } from "@/lib/queries";
import type { Speak } from "@/lib/speak";
import { useTime } from "@/lib/time";

const LIMIT = 30;

/** The same periods as in the overview, counted in the same way: whole days, and today is one of them. */
const PERIODS = [1, 7, 30, 90];

export const periodsIn = (t: Speak) =>
  PERIODS.map((days) => ({
    value: String(days),
    label: days === 1 ? t("filter::Today") : t("Last {count} day | Last {count} days", { count: days }),
  }));

export const daysOf = (period: string) => PERIODS.find((days) => String(days) === period);

export function usePeopleOptions() {
  return (usePeople().data ?? []).map(({ id, full_name }) => ({ value: id, label: full_name }));
}

const NAMES = ["q", "person", "channel", "tool", "days", "rated"] as const;

export function AdminConversations() {
  const t = useT();
  const { values, set, offset, goTo, isFiltered } = useFilters(NAMES);
  const time = useTime();
  const people = usePeopleOptions();
  const tools = useToolMatrix().data?.tools ?? [];
  const conversations = useAllConversations({
    q: values.q,
    user_id: values.person || undefined,
    channel: (values.channel || undefined) as "chat" | "voice" | undefined,
    tool: values.tool || undefined,
    badly_rated: values.rated === "bad",
    days: daysOf(values.days),
    limit: LIMIT,
    offset,
  });
  return (
    <Page wide>
      <PageHeader
        title={t("Conversations")}
        description={t(
          "What everybody asked the assistant. When you open one, that is written to the audit log.",
        )}
      />
      <FilterRow>
        <SearchField
          label={t("Search in titles and messages")}
          value={values.q}
          onChange={(q) => set({ q })}
        />
        <Filter
          label={t("Person")}
          any={t("Everybody")}
          value={values.person}
          onChange={(person) => set({ person })}
          options={people}
        />
        <Filter
          label={t("How it began")}
          any={t("Written and spoken")}
          value={values.channel}
          onChange={(channel) => set({ channel })}
          options={[
            { value: "chat", label: t("conversations::Written") },
            { value: "voice", label: t("conversations::Spoken") },
          ]}
        />
        <Filter
          label={t("What the assistant did")}
          any={t("Any action")}
          value={values.tool}
          onChange={(tool) => set({ tool })}
          options={tools.map(({ name, title }) => ({ value: name, label: title }))}
        />
        <Filter
          label={t("When")}
          any={t("Any time")}
          value={values.days}
          onChange={(days) => set({ days })}
          options={periodsIn(t)}
        />
        <Button
          variant="outline"
          aria-pressed={values.rated === "bad"}
          onClick={() => set({ rated: values.rated === "bad" ? "" : "bad" })}
          className="aria-pressed:bg-accent aria-pressed:ring-primary"
        >
          <ThumbsDownIcon /> {t("Did not help")}
        </Button>
      </FilterRow>
      <Sheet>
        {hasFailed(conversations) ? (
          <Problem error={conversations.error} retry={() => void conversations.refetch()} />
        ) : !conversations.data ? (
          <Loading rows={8} />
        ) : conversations.data.total === 0 ? (
          <Empty
            title={isFiltered ? t("No conversation fits") : t("Nobody has asked anything yet")}
            action={
              isFiltered && (
                <Button
                  variant="outline"
                  onClick={() => set(Object.fromEntries(NAMES.map((name) => [name, ""])))}
                >
                  {t("Clear the filters")}
                </Button>
              )
            }
          />
        ) : (
          <>
            <Table>
              <thead className="max-md:sr-only">
                <tr className="border-b">
                  <Head>{t("Conversation")}</Head>
                  <Head>{t("Person")}</Head>
                  <Head className="text-right">{t("Questions")}</Head>
                  <Head className="text-right">{t("Actions")}</Head>
                  <Head className="text-right">{t("Cost")}</Head>
                  <Head>{t("Last message")}</Head>
                </tr>
              </thead>
              <tbody>
                {conversations.data.items.map((one) => (
                  <Row
                    key={one.id}
                    className="relative hover:bg-secondary/60 max-md:grid max-md:gap-0.5 max-md:px-4 max-md:py-3"
                  >
                    <Cell className="w-full max-w-0 max-md:w-auto max-md:max-w-none max-md:p-0 max-md:first:pl-0">
                      <span className="flex items-center gap-2">
                        <Link
                          href={`/admin/conversations/${one.id}`}
                          className="truncate font-semibold after:absolute after:inset-0"
                        >
                          {one.title}
                        </Link>
                        {one.bad_ratings > 0 && (
                          <ThumbsDownIcon
                            role="img"
                            aria-label={t("An answer did not help")}
                            className="size-3.5 shrink-0 text-destructive"
                          />
                        )}
                      </span>
                      <span className="block truncate text-xs text-muted-foreground md:hidden">
                        {[
                          one.user.full_name,
                          t("{count} question | {count} questions", { count: one.question_count }),
                          time.ago(one.last_message_at),
                        ].join(" · ")}
                      </span>
                    </Cell>
                    <Cell className="max-w-44 max-md:hidden">
                      <PersonName person={one.user} />
                    </Cell>
                    <Cell className="text-right tabular-nums max-md:hidden">{one.question_count}</Cell>
                    <Cell className="text-right tabular-nums max-md:hidden">
                      {one.tool_call_count || "—"}
                    </Cell>
                    <Cell className="text-right tabular-nums max-md:hidden">{t.money(one.cost_micros)}</Cell>
                    <Cell className="whitespace-nowrap text-muted-foreground max-md:hidden">
                      {time.ago(one.last_message_at)}
                    </Cell>
                  </Row>
                ))}
              </tbody>
            </Table>
            <Pager total={conversations.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
          </>
        )}
      </Sheet>
    </Page>
  );
}
