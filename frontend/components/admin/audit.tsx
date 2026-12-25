"use client";

import Link from "next/link";
import { useState } from "react";

import { How, placeOfEntry } from "@/components/activity/feed";
import { daysOf, periodsIn, usePeopleOptions } from "@/components/admin/conversations";
import { Filter, FilterRow, SearchField } from "@/components/filters";
import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import { AppLink } from "@/components/link-chip";
import { Empty, Facts, Loading, Page, PageHeader, Problem, Sheet } from "@/components/page";
import { Pager } from "@/components/pager";
import { LAMPS, WORDS } from "@/components/tool-call-card";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogContent } from "@/components/ui/dialog";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useAuditLog } from "@/lib/admin";
import { useFilters } from "@/lib/filters";
import { options, VIA } from "@/lib/labels";
import { hasFailed } from "@/lib/queries";
import type { Plain } from "@/lib/speak";
import { useTime } from "@/lib/time";
import type { Audit, ToolCall, Via } from "@/types";

const LIMIT = 50;

/** The first part of an action says what it is about. */
const WHAT: Record<string, Plain> = {
  tool: "What the assistant did",
  "tool.failed": "… that did not work",
  "tool.declined": "… that somebody declined",
  "tool.denied": "… that was not allowed",
  task: "Tasks",
  client: "Clients",
  note: "Notes",
  document: "Documents",
  workflow: "Workflows",
  conversation: "Conversations",
  auth: "audit::Signing in",
  permission: "Permissions",
  assistant: "Versions of the assistant",
  user: "People",
  team: "Teams",
  settings: "Settings",
};

type Outcome = { lamp: LampState; words: Plain };

/** Where an entry is not about something that was done. */
const OUTCOMES: Record<string, Outcome> = {
  "auth.failed": { lamp: "failed", words: "audit::Refused" },
  "auth.token_reuse_detected": { lamp: "failed", words: "audit::Suspicious" },
  "document.failed": { lamp: "failed", words: "action::Did not work" },
  "workflow.failed": { lamp: "failed", words: "action::Did not work" },
  "workflow.cancelled": { lamp: "skipped", words: "action::Stopped" },
};

/** The same words as in the conversation. Nobody should take something that was declined for something done. */
export function outcomeOf(action: string): Outcome | null {
  const [what, status] = action.split(".") as [string, ToolCall["status"]];
  if (what !== "tool") return OUTCOMES[action] ?? null;
  return status === "succeeded" || !WORDS[status] ? null : { lamp: LAMPS[status], words: WORDS[status] };
}

const NAMES = ["q", "person", "what", "how", "days", "conversation"] as const;

export function AuditLog() {
  const t = useT();
  const { values, set, offset, goTo, isFiltered } = useFilters(NAMES);
  const time = useTime();
  const people = usePeopleOptions();
  const [open, setOpen] = useState<Audit | null>(null);
  const log = useAuditLog({
    q: values.q,
    person_id: values.person || undefined,
    action: values.what || undefined,
    via: (values.how || undefined) as Via | undefined,
    days: daysOf(values.days),
    conversation_id: values.conversation || undefined,
    limit: LIMIT,
    offset,
  });
  const clear = () => set(Object.fromEntries(NAMES.map((name) => [name, ""])));
  return (
    <Page wide>
      <PageHeader
        title={t("Audit log")}
        description={t(
          "Everything that happened: what people did, what the assistant did for them, and what was not allowed. Nobody can change or delete an entry.",
        )}
      />
      <FilterRow>
        <SearchField label={t("Search")} value={values.q} onChange={(q) => set({ q })} />
        <Filter
          label={t("Person")}
          any={t("Everybody")}
          value={values.person}
          onChange={(person) => set({ person })}
          options={people}
        />
        <Filter
          label={t("filter::What")}
          any={t("Everything")}
          value={values.what}
          onChange={(what) => set({ what })}
          options={options(t, WHAT)}
        />
        <Filter
          label={t("How")}
          any={t("In any way")}
          value={values.how}
          onChange={(how) => set({ how })}
          options={options(t, VIA)}
        />
        <Filter
          label={t("When")}
          any={t("Any time")}
          value={values.days}
          onChange={(days) => set({ days })}
          options={periodsIn(t)}
        />
        {values.conversation && (
          <Button variant="outline" onClick={() => set({ conversation: "" })}>
            {t("Only one conversation: show all")}
          </Button>
        )}
      </FilterRow>
      <Sheet>
        {hasFailed(log) ? (
          <Problem error={log.error} retry={() => void log.refetch()} />
        ) : !log.data ? (
          <Loading rows={10} />
        ) : log.data.total === 0 ? (
          <Empty
            title={isFiltered ? t("No entry fits") : t("Nothing has happened yet")}
            action={
              isFiltered && (
                <Button variant="outline" onClick={clear}>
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
                  <Head>{t("When")}</Head>
                  <Head>{t("filter::Who")}</Head>
                  <Head>{t("filter::What")}</Head>
                  <Head>{t("How")}</Head>
                </tr>
              </thead>
              <tbody>
                {log.data.items.map((entry) => (
                  <Row
                    key={entry.id}
                    className="relative align-top hover:bg-secondary/60 max-md:grid max-md:grid-cols-[1fr_auto] max-md:gap-x-3 max-md:gap-y-0.5 max-md:px-4 max-md:py-2.5"
                  >
                    <Cell className="py-2 align-top whitespace-nowrap text-muted-foreground tabular-nums max-md:order-2 max-md:p-0 max-md:text-xs max-md:first:pl-0">
                      {time.stamp(entry.created_at)}
                    </Cell>
                    <Cell className="max-w-44 truncate py-2 align-top max-md:order-1 max-md:p-0 max-md:text-xs max-md:text-muted-foreground">
                      {entry.actor_name}
                    </Cell>
                    <Cell className="w-full py-2 align-top max-md:order-3 max-md:col-span-2 max-md:p-0">
                      <button
                        type="button"
                        onClick={() => setOpen(entry)}
                        className="rounded-xs text-left wrap-anywhere after:absolute after:inset-0"
                      >
                        <OutcomeMark action={entry.action} />
                        {entry.summary}
                      </button>
                    </Cell>
                    <Cell className="py-2 align-top text-xs whitespace-nowrap text-muted-foreground max-md:hidden">
                      {entry.via === "app" ? t(VIA.app) : <How via={entry.via} />}
                    </Cell>
                  </Row>
                ))}
              </tbody>
            </Table>
            <Pager total={log.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
          </>
        )}
      </Sheet>
      <Dialog open={open !== null} onOpenChange={(next) => !next && setOpen(null)}>
        {open && <Details entry={open} />}
      </Dialog>
    </Page>
  );
}

function OutcomeMark({ action }: { action: string }) {
  const t = useT();
  const outcome = outcomeOf(action);
  if (!outcome) return null;
  return (
    <strong className="mr-1.5">
      <Lamp state={outcome.lamp} className="mr-1.5 inline-block align-[-0.1em]" />
      {t(outcome.words)}:
    </strong>
  );
}

function Details({ entry }: { entry: Audit }) {
  const t = useT();
  const time = useTime();
  const place = placeOfEntry(entry);
  const data = Object.entries(entry.data ?? {});
  const mono = (text: string | null) => text && <code className="font-mono text-xs">{text}</code>;
  return (
    <DialogContent title={entry.summary} placement="side">
      <DialogBody className="grid content-start gap-5">
        <Facts
          className="sm:grid-cols-2"
          items={[
            [t("When"), time.full(entry.created_at)],
            [t("filter::Who"), entry.actor_name],
            [t("How"), t(VIA[entry.via])],
            [t("Outcome"), t(outcomeOf(entry.action)?.words ?? "action::Done")],
            [t("Action"), mono(entry.action)],
            [
              t("audit::About"),
              entry.entity_label &&
                (place ? <AppLink href={place}>{entry.entity_label}</AppLink> : entry.entity_label),
            ],
            [t("Network address"), mono(entry.ip)],
            [t("audit::Request"), mono(entry.request_id)],
          ]}
        />
        {data.length > 0 && (
          <div className="grid gap-1.5">
            <h3 className="text-sm">{t("Details")}</h3>
            <dl className="grid gap-1 rounded-md bg-secondary px-3 py-2 font-mono text-[0.8rem]">
              {data.map(([name, value]) => (
                <div key={name} className="flex gap-2">
                  <dt className="shrink-0 text-muted-foreground">{name}</dt>
                  <dd className="min-w-0 whitespace-pre-wrap wrap-anywhere">
                    {typeof value === "string" ? value : JSON.stringify(value, null, 1)}
                  </dd>
                </div>
              ))}
            </dl>
          </div>
        )}
        {entry.conversation_id && (
          <p className="text-sm">
            <Link
              href={`/admin/conversations/${entry.conversation_id}`}
              className="rounded-xs font-semibold text-primary hover:underline"
            >
              {t("Open the conversation")}
            </Link>
          </p>
        )}
      </DialogBody>
    </DialogContent>
  );
}
