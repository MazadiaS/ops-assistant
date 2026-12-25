"use client";

import { Building2Icon, MessageSquareTextIcon, MicIcon, WorkflowIcon } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { useT } from "@/components/language";
import { Avatar } from "@/components/person";
import { VIA } from "@/lib/labels";
import { useTime } from "@/lib/time";
import { cn, groupBy } from "@/lib/utils";
import type { Activity, Via } from "@/types";

const ICONS: Partial<Record<Via, typeof MicIcon>> = {
  chat: MessageSquareTextIcon,
  voice: MicIcon,
  workflow: WorkflowIcon,
};

/** Where an entry leads to, if there is a page for it. */
export function placeOfEntry(
  entry: Pick<Activity, "entity_type" | "entity_id" | "entity_label">,
): string | null {
  const { entity_type: type, entity_id: id, entity_label: label } = entry;
  if (type === "task") {
    const number = /^#(\d+)/.exec(label ?? "")?.[1];
    return number ? `/tasks/${number}` : null;
  }
  if (!id) return null;
  if (type === "client") return `/clients/${id}`;
  if (type === "document") return `/knowledge/${id}`;
  if (type === "workflow_run") return `/workflows/runs/${id}`;
  return null;
}

const TOGETHER_MS = 10 * 60_000;

/** "Changed task #1042: status done" is what was changed, and how. */
function partsOf(summary: string): [string, string] | null {
  const at = summary.indexOf(": ");
  return at < 0 ? null : [summary.slice(0, at), summary.slice(at + 2)];
}

/**
 * Somebody who gives a task a date, a priority and a colleague has done one thing, not three. The
 * entries come with the newest first, and what is combined is told in the order in which it happened.
 */
export function combine(entries: Activity[]): Activity[] {
  const result: Activity[] = [];
  for (const entry of entries) {
    const later = result.at(-1);
    const [now, then] = [partsOf(entry.summary), later && partsOf(later.summary)];
    const isPartOfIt =
      later &&
      now &&
      then &&
      now[0] === then[0] &&
      entry.action.endsWith(".updated") &&
      later.action === entry.action &&
      later.actor_id === entry.actor_id &&
      later.via === entry.via &&
      later.entity_id === entry.entity_id &&
      Date.parse(later.created_at) - Date.parse(entry.created_at) < TOGETHER_MS;
    if (isPartOfIt) result[result.length - 1] = { ...later, summary: `${now[0]}: ${now[1]}, ${then[1]}` };
    else result.push(entry);
  }
  return result;
}

/** What has happened, day by day, the newest first. */
export function Feed({
  entries,
  isPlain,
  withoutClient,
  heading: Heading = "h3",
}: {
  entries: Activity[];
  /** On the page of the very thing that all of it is about. */
  isPlain?: boolean;
  withoutClient?: boolean;
  /** For the days. It depends on what is above the list. */
  heading?: "h2" | "h3";
}) {
  const time = useTime();
  const days = groupBy(combine(entries), (entry) => time.dayOf(entry.created_at));
  return (
    <div className="grid gap-5">
      {days.map(([day, list]) => (
        <section key={day} className="grid gap-1">
          <Heading className="text-xs font-semibold tracking-normal text-muted-foreground">
            {time.heading(day)}
          </Heading>
          <ul>
            {list.map((entry) => (
              <Entry
                key={entry.id}
                entry={entry}
                time={time.clock(entry.created_at)}
                isPlain={isPlain}
                withoutClient={withoutClient}
              />
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Entry({
  entry,
  time,
  isPlain,
  withoutClient,
}: {
  entry: Activity;
  time: string;
  isPlain?: boolean;
  withoutClient?: boolean;
}) {
  const { client, summary } = entry;
  const place = isPlain ? null : placeOfEntry(entry);
  return (
    <li
      className={cn(
        "relative flex items-start gap-3 border-b py-2.5 text-sm last:border-b-0",
        place && "hover:bg-secondary/60",
      )}
    >
      <Avatar name={entry.actor_name} className="mt-0.5" />
      <div className="grid min-w-0 flex-1 gap-0.5">
        <p className="wrap-anywhere">{place ? <Linked entry={entry} place={place} /> : summary}</p>
        <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
          {entry.actor_name}
          <How via={entry.via} />
          {client && !isPlain && !withoutClient && !summary.includes(client.name) && (
            <Link
              href={`/clients/${client.id}`}
              // High enough for a finger, also right below a link in the sentence. The line does not grow with it.
              className="relative z-10 -my-1 inline-flex min-h-6 items-center gap-1 rounded-xs hover:text-foreground hover:underline"
            >
              <Building2Icon aria-hidden className="size-3" />
              {client.name}
            </Link>
          )}
        </p>
      </div>
      <time dateTime={entry.created_at} className="shrink-0 pt-px text-xs text-muted-foreground tabular-nums">
        {time}
      </time>
    </li>
  );
}

/**
 * The whole entry leads to the thing. Its name is the link, so that one sees that, and hears it once. A note
 * does not name its client: there, the client below it is the link.
 */
function Linked({ entry, place }: { entry: Activity; place: string }) {
  const { summary, client, entity_label: label } = entry;
  const name = entry.entity_type === "task" ? /#\d+/.exec(summary)?.[0] : label;
  const at = name ? summary.indexOf(name) : -1;
  if (at < 0 && client) return summary;
  const [begin, end] = at < 0 ? [0, summary.length] : [at, at + name!.length];
  return (
    <>
      {summary.slice(0, begin)}
      <Link href={place} className="font-semibold text-primary after:absolute after:inset-0 hover:underline">
        {summary.slice(begin, end)}
      </Link>
      {summary.slice(end)}
    </>
  );
}

/** Whether a person did it by hand, or asked the assistant for it. */
export function How({ via }: { via: Via }): ReactNode {
  const t = useT();
  if (via === "app") return null;
  const Icon = ICONS[via];
  return (
    <span className="inline-flex items-center gap-1">
      {Icon && <Icon aria-hidden className="size-3" />}
      {t(VIA[via])}
    </span>
  );
}
