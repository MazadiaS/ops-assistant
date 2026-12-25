"use client";

import { MailIcon, PencilIcon, PhoneIcon, PlusIcon, StarIcon } from "lucide-react";
import Link from "next/link";
import { useId, useState, type ReactNode } from "react";

import { Feed } from "@/components/activity/feed";
import { AskButton } from "@/components/ask-button";
import { ClientForm } from "@/components/clients/client-form";
import { ClientStatusMark } from "@/components/clients/client-list";
import { ContactForm } from "@/components/clients/contact-form";
import { useT } from "@/components/language";
import { Markdown } from "@/components/markdown";
import {
  Empty,
  Facts,
  Loading,
  Page,
  PageHeader,
  Problem,
  Sheet,
  SheetHeader,
  ShowMore,
} from "@/components/page";
import { NewTask } from "@/components/tasks/task-form";
import { TaskTable } from "@/components/tasks/task-table";
import { Button } from "@/components/ui/button";
import { Dialog, DialogTrigger } from "@/components/ui/dialog";
import { Textarea } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api-client";
import { useOutgoing } from "@/lib/drafts";
import { useMediaQuery } from "@/lib/hooks";
import { DOCUMENT_KIND, UNFINISHED } from "@/lib/labels";
import { hasFailed, useActivity, useClient, useDocuments, useSaving, useTasks } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { useTime } from "@/lib/time";
import { useTitle } from "@/lib/title";
import { cn } from "@/lib/utils";
import { tooLong } from "@/lib/validation";
import type { Client, Contact } from "@/types";

export function ClientPage({ id }: { id: string }) {
  const t = useT();
  const client = useClient(id);
  if (hasFailed(client))
    return (
      <Page>
        <PageHeader title={t("Client")} back={{ href: "/clients", label: t("Clients") }} />
        <Problem error={client.error} retry={() => void client.refetch()} />
      </Page>
    );
  if (!client.data) return <Loading className="mx-auto max-w-5xl pt-10" />;
  return <Details client={client.data} />;
}

function Details({ client }: { client: Client }) {
  const t = useT();
  const { isAtLeast } = useSession();
  const [isEditing, setEditing] = useState(false);
  const isWide = useMediaQuery("(min-width: 1024px)");
  useTitle(client.name);
  return (
    <Page wide className="max-w-6xl">
      <PageHeader
        back={{ href: "/clients", label: t("Clients") }}
        title={
          <span className="inline-flex flex-wrap items-center gap-2.5">
            {client.name} <ClientStatusMark status={client.status} />
          </span>
        }
        description={[client.industry, client.location].filter(Boolean).join(" · ")}
        actions={
          <>
            <AskButton question={t("Catch me up on {name}", { name: client.name })}>
              {t("Catch me up")}
            </AskButton>
            {isAtLeast("manager") && (
              <Dialog open={isEditing} onOpenChange={setEditing}>
                <DialogTrigger asChild>
                  <Button variant="outline">
                    <PencilIcon /> {t("Edit")}
                  </Button>
                </DialogTrigger>
                <ClientForm client={client} onDone={() => setEditing(false)} />
              </Dialog>
            )}
          </>
        }
      />
      <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_20rem]">
        <div className="grid min-w-0 gap-5">
          {client.about && (
            <section aria-label={t("Good to know")}>
              <Markdown>{client.about}</Markdown>
            </section>
          )}
          {isWide ? (
            <>
              <Tasks client={client} />
              <History client={client} />
            </>
          ) : (
            // Whoever is on the way there wants to call somebody, or to write down what was said.
            <>
              <Contacts client={client} />
              <History client={client} size={5} />
              <Tasks client={client} />
              <Agreement client={client} />
              <Documents client={client} />
            </>
          )}
        </div>
        {isWide && (
          <aside className="grid min-w-0 gap-5">
            <Agreement client={client} />
            <Contacts client={client} />
            <Documents client={client} />
          </aside>
        )}
      </div>
    </Page>
  );
}

function Agreement({ client }: { client: Client }) {
  const t = useT();
  const time = useTime();
  const { contract } = client;
  return (
    <Sheet aria-label={t("Agreement")} className="p-4">
      <Facts
        // A web address needs the whole line.
        className="grid-cols-2 *:last:col-span-2"
        items={[
          [t("Plan"), client.plan || t("plan::None")],
          [
            t("Response time"),
            client.response_hours && t("{count} hour | {count} hours", { count: client.response_hours }),
          ],
          [t("Account manager"), client.account_manager?.full_name ?? t("Nobody")],
          [t("Team"), client.team.name],
          [
            t("Monthly value"),
            contract?.monthly_value_cents && t.dollars(contract.monthly_value_cents / 100),
          ],
          [t("Renews"), contract?.renews_on && time.date(contract.renews_on)],
          [t("Also called"), client.aliases.join(", ")],
          [t("Website"), client.website && <Website address={client.website} />],
        ]}
      />
    </Sheet>
  );
}

function Website({ address }: { address: string }) {
  // Somebody typed it in. Only what a browser can open safely becomes a link.
  if (!/^https?:\/\//i.test(address)) return address;
  return (
    <a
      href={address}
      target="_blank"
      rel="noopener noreferrer"
      className="rounded-xs font-semibold text-primary hover:underline"
    >
      {address.replace(/^https?:\/\/(www\.)?/i, "").replace(/\/$/, "")}
    </a>
  );
}

/** The most urgent ones. The list of tasks has all of them. */
const MOST_TASKS = 5;

function Tasks({ client }: { client: Client }) {
  const t = useT();
  const [isCreating, setCreating] = useState(false);
  const tasks = useTasks({ client_id: client.id, status: UNFINISHED, limit: MOST_TASKS });
  const total = tasks.data?.total ?? 0;
  return (
    <Sheet>
      <SheetHeader
        title={total ? t("Unfinished tasks ({count})", { count: total }) : t("Unfinished tasks")}
        actions={
          <Dialog open={isCreating} onOpenChange={setCreating}>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm">
                <PlusIcon /> {t("New task")}
              </Button>
            </DialogTrigger>
            <NewTask client={{ id: client.id, name: client.name }} onDone={() => setCreating(false)} />
          </Dialog>
        }
        className="border-b"
      />
      {hasFailed(tasks) ? (
        <Problem error={tasks.error} retry={() => void tasks.refetch()} />
      ) : !tasks.data ? (
        <Loading rows={3} />
      ) : total === 0 ? (
        <Empty title={t("Nothing to do")} className="py-8" />
      ) : (
        <TaskTable tasks={tasks.data.items} withoutClient />
      )}
      <p className="border-t px-4 py-2.5 text-sm">
        <Link
          href={`/tasks?client=${client.id}${total > MOST_TASKS ? "" : "&status=all"}`}
          className="rounded-xs font-semibold text-primary hover:underline"
        >
          {total > MOST_TASKS ? t("Show all {count}", { count: total }) : t("Show the finished ones, too")}
        </Link>
      </p>
    </Sheet>
  );
}

function Contacts({ client }: { client: Client }) {
  const t = useT();
  const [editing, setEditing] = useState<Contact | "new" | null>(null);
  return (
    <Sheet>
      <SheetHeader
        title={t("Contacts")}
        actions={
          <Button variant="outline" size="sm" onClick={() => setEditing("new")}>
            <PlusIcon /> {t("button::Add")}
          </Button>
        }
        className="border-b"
      />
      {client.contacts.length === 0 ? (
        <Empty title={t("No contacts yet")} className="py-8" />
      ) : (
        <ul>
          {client.contacts.map((contact) => (
            <li
              key={contact.id}
              className="grid grid-cols-[minmax(0,1fr)] gap-1 border-b px-4 py-3 text-sm last:border-b-0"
            >
              <div className="flex items-start justify-between gap-2">
                <div className="grid min-w-0">
                  <span className="flex items-center gap-1.5 font-semibold">
                    {contact.name}
                    {contact.is_primary && (
                      <StarIcon
                        role="img"
                        aria-label={t("Main contact")}
                        className="size-3.5 fill-current text-primary"
                      />
                    )}
                  </span>
                  <span className="text-xs text-muted-foreground">{contact.title}</span>
                </div>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={t("Edit {name}", { name: contact.name })}
                  onClick={() => setEditing(contact)}
                  className="-my-1 -mr-2"
                >
                  <PencilIcon />
                </Button>
              </div>
              {contact.phone && (
                <Reach icon={<PhoneIcon />} href={`tel:${contact.phone.replace(/[^+\d]/g, "")}`}>
                  {contact.phone}
                </Reach>
              )}
              {contact.email && (
                <Reach icon={<MailIcon />} href={`mailto:${contact.email}`}>
                  {contact.email}
                </Reach>
              )}
            </li>
          ))}
        </ul>
      )}
      <Dialog open={editing !== null} onOpenChange={(open) => !open && setEditing(null)}>
        {editing && (
          <ContactForm
            clientId={client.id}
            contact={editing === "new" ? null : editing}
            onDone={() => setEditing(null)}
          />
        )}
      </Dialog>
    </Sheet>
  );
}

function Reach({ icon, href, children }: { icon: ReactNode; href: string; children: ReactNode }) {
  return (
    <a
      href={href}
      className="flex w-fit max-w-full items-baseline gap-2 rounded-xs hover:underline pointer-coarse:py-1.5 [&_svg]:size-3.5 [&_svg]:shrink-0 [&_svg]:self-center [&_svg]:text-muted-foreground"
    >
      {icon}
      <span className="min-w-0 wrap-anywhere">{children}</span>
    </a>
  );
}

function Documents({ client }: { client: Client }) {
  const t = useT();
  const documents = useDocuments({ client_id: client.id, limit: 20 });
  if (!documents.data?.items.length) return null;
  return (
    <Sheet>
      <SheetHeader title={t("Documents")} className="border-b" />
      <ul>
        {documents.data.items.map((document) => (
          <li key={document.id} className="border-b last:border-b-0">
            <Link
              href={`/knowledge/${document.id}`}
              className="grid px-4 py-2.5 text-sm hover:bg-secondary/60 focus-visible:-outline-offset-2"
            >
              <span className="truncate font-semibold">{document.title}</span>
              <span className="text-xs text-muted-foreground">{t(DOCUMENT_KIND[document.kind])}</span>
            </Link>
          </li>
        ))}
      </ul>
    </Sheet>
  );
}

function History({ client, size = 15 }: { client: Client; size?: number }) {
  const t = useT();
  const { text, change, take, giveBack } = useOutgoing(`client/${client.id}/note`);
  const hint = useId();
  const activity = useActivity({ client_id: client.id }, size);
  const add = useSaving(
    (body: string) =>
      unwrap(
        api.POST("/api/v1/clients/{client_id}/notes", {
          params: { path: { client_id: client.id } },
          body: { note: body },
        }),
      ),
    ["activity"],
    { onError: (_, sent) => giveBack(sent) },
  );
  const problem = tooLong(t, text, "note");
  const canSend = text.trim() !== "" && !problem && !add.isPending;
  return (
    <Sheet>
      <SheetHeader title={t("What happened")} className="border-b" />
      <div className="grid gap-5 p-4">
        <form
          onSubmit={(event) => {
            event.preventDefault();
            if (canSend) add.mutate(take());
          }}
          className="flex flex-wrap items-end gap-2"
        >
          <Textarea
            aria-label={t("A note about this client")}
            aria-invalid={problem ? true : undefined}
            aria-describedby={hint}
            placeholder={t("Log a call, a visit or anything worth knowing")}
            rows={1}
            value={text}
            onChange={(event) => change(event.target.value)}
            className="min-h-9 flex-1 basis-40 py-1.5 pointer-coarse:min-h-11 pointer-coarse:py-2.5"
          />
          <Button type="submit" variant="outline" aria-disabled={!canSend}>
            {add.isPending ? t("Saving…") : t("Log it")}
          </Button>
          {problem ? (
            <p id={hint} role="alert" className="basis-full text-sm text-destructive">
              {problem}
            </p>
          ) : (
            <p
              id={hint}
              className={cn("basis-full text-xs text-muted-foreground", !text.trim() && "sr-only")}
            >
              {t("Everybody in {team} can read it. It cannot be changed later.", {
                team: client.team.name,
              })}
            </p>
          )}
        </form>
        {hasFailed(activity) ? (
          <Problem error={activity.error} retry={() => void activity.refetch()} />
        ) : !activity.data ? (
          <Loading rows={4} className="p-0" />
        ) : activity.data.entries.length === 0 ? (
          <p className="text-sm text-muted-foreground">{t("Nothing yet.")}</p>
        ) : (
          <>
            <Feed entries={activity.data.entries} withoutClient />
            <ShowMore pages={activity}>{t("Show older entries")}</ShowMore>
          </>
        )}
      </div>
    </Sheet>
  );
}
