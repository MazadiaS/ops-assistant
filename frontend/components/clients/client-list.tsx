"use client";

import { PlusIcon } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { ClientForm } from "@/components/clients/client-form";
import { Filter, FilterRow, SearchField } from "@/components/filters";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet } from "@/components/page";
import { Pager } from "@/components/pager";
import { PersonName } from "@/components/person";
import { Button } from "@/components/ui/button";
import { Dialog, DialogTrigger } from "@/components/ui/dialog";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useFilters } from "@/lib/filters";
import { CLIENT_STATUS, options } from "@/lib/labels";
import { hasFailed, useClients, useTeams } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { cn } from "@/lib/utils";
import type { ClientStatus } from "@/types";

const LIMIT = 50;

export function ClientList() {
  const t = useT();
  const { me, isAtLeast } = useSession();
  const router = useRouter();
  const [isCreating, setCreating] = useState(false);
  const { values, set, offset, goTo, isFiltered } = useFilters(["q", "status", "team"]);
  const teams = useTeams().data ?? [];
  const mine = me.user.all_teams ? teams : teams.filter(({ id }) => me.teams.some((team) => team.id === id));
  const clients = useClients({
    q: values.q,
    status: (values.status || undefined) as ClientStatus | undefined,
    team_id: values.team || undefined,
    limit: LIMIT,
    offset,
  });

  return (
    <Page wide>
      <PageHeader
        title={t("Clients")}
        actions={
          isAtLeast("manager") && (
            <Dialog open={isCreating} onOpenChange={setCreating}>
              <DialogTrigger asChild>
                <Button>
                  <PlusIcon /> {t("New client")}
                </Button>
              </DialogTrigger>
              <ClientForm
                onDone={(client) => {
                  setCreating(false);
                  router.push(`/clients/${client.id}`);
                }}
              />
            </Dialog>
          )
        }
      />
      <FilterRow>
        <SearchField label={t("Search clients")} value={values.q} onChange={(q) => set({ q })} />
        <Filter
          label={t("Status")}
          any={t("Any status")}
          value={values.status}
          onChange={(status) => set({ status })}
          options={options(t, CLIENT_STATUS)}
        />
        {mine.length > 1 && (
          <Filter
            label={t("Team")}
            any={t("All my teams")}
            value={values.team}
            onChange={(team) => set({ team })}
            options={mine.map(({ id, name }) => ({ value: id, label: name }))}
          />
        )}
      </FilterRow>
      <Sheet>
        {hasFailed(clients) ? (
          <Problem error={clients.error} retry={() => void clients.refetch()} />
        ) : !clients.data ? (
          <Loading rows={6} />
        ) : clients.data.total === 0 ? (
          <Empty
            title={isFiltered ? t("No client fits") : t("No clients yet")}
            action={
              isFiltered && (
                <Button variant="outline" onClick={() => set({ q: "", status: "", team: "" })}>
                  {t("Show all clients")}
                </Button>
              )
            }
          >
            {isFiltered
              ? t("It may belong to another team, or be written differently.")
              : t("The clients of your teams appear here.")}
          </Empty>
        ) : (
          <>
            <Table>
              <thead className="max-md:sr-only">
                <tr className="border-b">
                  <Head>{t("Client")}</Head>
                  <Head>{t("Plan")}</Head>
                  <Head>{t("Account manager")}</Head>
                  <Head>{t("Team")}</Head>
                  <Head className="text-right">{t("Unfinished tasks")}</Head>
                </tr>
              </thead>
              <tbody>
                {clients.data.items.map((client) => (
                  <Row
                    key={client.id}
                    className="relative hover:bg-secondary/60 max-md:grid max-md:grid-cols-[1fr_auto] max-md:items-center max-md:gap-x-3 max-md:px-4 max-md:py-3"
                  >
                    <Cell className="w-full max-w-0 max-md:w-auto max-md:max-w-none max-md:p-0 max-md:first:pl-0">
                      <span className="flex items-center gap-x-2 max-md:flex-wrap">
                        <Link
                          href={`/clients/${client.id}`}
                          className="truncate font-semibold after:absolute after:inset-0"
                        >
                          {client.name}
                        </Link>
                        <ClientStatusMark status={client.status} />
                      </span>
                      <span className="block truncate text-xs text-muted-foreground">
                        {[client.industry, client.location].filter(Boolean).join(" · ")}
                      </span>
                    </Cell>
                    <Cell className="whitespace-nowrap max-md:hidden">{client.plan || "—"}</Cell>
                    <Cell className="max-w-48 max-md:hidden">
                      <PersonName person={client.account_manager} />
                    </Cell>
                    <Cell className="whitespace-nowrap max-md:hidden">{client.team.name}</Cell>
                    <Cell className="text-right whitespace-nowrap tabular-nums max-md:grid max-md:justify-items-end max-md:p-0 max-md:last:pr-0">
                      {client.urgent_tasks > 0 && (
                        <span className="font-semibold text-destructive md:mr-2">
                          {t("{count} urgent", { count: client.urgent_tasks })}
                        </span>
                      )}
                      <span className="max-md:sr-only">{client.open_tasks}</span>
                      <span aria-hidden className="md:hidden">
                        {client.open_tasks > 0 &&
                          t("{count} task | {count} tasks", { count: client.open_tasks })}
                      </span>
                    </Cell>
                  </Row>
                ))}
              </tbody>
            </Table>
            <Pager total={clients.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
          </>
        )}
      </Sheet>
    </Page>
  );
}

/** Only what is out of the ordinary. That a client is active goes without saying. */
export function ClientStatusMark({ status }: { status: ClientStatus }) {
  const t = useT();
  if (status === "active") return null;
  return (
    <span
      className={cn(
        "shrink-0 rounded-sm px-1.5 py-0.5 text-xs font-semibold ring-1 ring-border ring-inset",
        status === "onboarding" ? "text-primary" : "text-muted-foreground",
      )}
    >
      {t(CLIENT_STATUS[status])}
    </span>
  );
}
