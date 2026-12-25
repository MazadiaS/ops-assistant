"use client";

import { PlusIcon } from "lucide-react";
import { useState } from "react";

import { Filter, FilterRow, filterStyle, SearchField } from "@/components/filters";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet } from "@/components/page";
import { Pager } from "@/components/pager";
import { ClientPicker, PersonPicker } from "@/components/pickers";
import { NewTask } from "@/components/tasks/task-form";
import { TaskTable } from "@/components/tasks/task-table";
import { Button } from "@/components/ui/button";
import { Dialog, DialogTrigger } from "@/components/ui/dialog";
import { Segments } from "@/components/ui/segments";
import { useFilters } from "@/lib/filters";
import { options, TASK_PRIORITY, UNFINISHED } from "@/lib/labels";
import { hasFailed, useClient, useColleagues, useTasks, useTeams } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { Plain } from "@/lib/speak";
import { cn } from "@/lib/utils";
import type { TaskPriority, TaskStatus } from "@/types";

const LIMIT = 50;

const WHOSE: Record<string, Plain> = {
  all: "tasks::Everyone’s",
  mine: "tasks::Mine",
  nobody: "tasks::Nobody’s",
};

const DUE: Record<"overdue" | "today" | "week", Plain> = {
  overdue: "tasks::Overdue",
  today: "tasks::Today",
  week: "tasks::Within a week",
};

/** Of many tasks. In other languages, that is another word than for a single one. */
const STATUSES: Record<TaskStatus, Plain> = {
  open: "tasks::Open",
  in_progress: "tasks::In progress",
  waiting: "tasks::Waiting",
  done: "tasks::Done",
  cancelled: "tasks::Cancelled",
};

export function TaskList() {
  const t = useT();
  const { me } = useSession();
  const [isCreating, setCreating] = useState(false);
  const { values, set, offset, goTo, isFiltered } = useFilters([
    "q",
    "whose",
    "status",
    "priority",
    "due",
    "team",
    "client",
    "person",
  ]);
  const client = useClient(values.client).data;
  const person = useColleagues().data?.find(({ id }) => id === values.person);
  const teams = useTeams().data ?? [];
  const mine = me.user.all_teams ? teams : teams.filter(({ id }) => me.teams.some((team) => team.id === id));
  const status = values.status || "open_all";
  const tasks = useTasks({
    q: values.q,
    status: status === "open_all" ? UNFINISHED : status === "all" ? undefined : [status as TaskStatus],
    priority: values.priority ? [values.priority as TaskPriority] : undefined,
    due: (values.due || undefined) as "overdue" | "today" | "week" | undefined,
    team_id: values.team || undefined,
    client_id: values.client || undefined,
    assignee_id: values.whose === "mine" ? me.user.id : values.person || undefined,
    unassigned: values.whose === "nobody" || undefined,
    limit: LIMIT,
    offset,
  });
  const counts = tasks.data?.counts;

  return (
    <Page wide>
      <PageHeader
        title={t("Tasks")}
        actions={
          <Dialog open={isCreating} onOpenChange={setCreating}>
            <DialogTrigger asChild>
              <Button>
                <PlusIcon /> {t("New task")}
              </Button>
            </DialogTrigger>
            <NewTask onDone={() => setCreating(false)} />
          </Dialog>
        }
      />
      <FilterRow
        active={
          [values.due, values.priority, values.client, values.person, values.team].filter(Boolean).length
        }
        more={
          <>
            <Filter
              label={t("Due")}
              any={t("Any date")}
              value={values.due}
              onChange={(due) => set({ due })}
              options={options(t, DUE)}
            />
            <Filter
              label={t("Priority")}
              any={t("Any priority")}
              value={values.priority}
              onChange={(priority) => set({ priority })}
              options={options(t, TASK_PRIORITY)}
            />
            <ClientPicker
              aria-label={t("Client")}
              none={t("Any client")}
              value={values.client ? { id: values.client, name: client?.name ?? "…" } : null}
              onChange={(one) => set({ client: one?.id ?? "" })}
              className={filterStyle(values.client !== "")}
            />
            <PersonPicker
              aria-label={t("Assigned to")}
              none={t("person::Anybody")}
              value={values.person ? { id: values.person, name: person?.full_name ?? "…" } : null}
              // "Mine" and "Nobody’s" say the same thing in another way.
              onChange={(one) => set({ person: one?.id ?? "", whose: "" })}
              className={filterStyle(values.person !== "")}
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
          </>
        }
      >
        <Segments
          label={t("Whose tasks")}
          value={values.whose || (values.person ? "" : "all")}
          onChange={(whose) => set({ whose: whose === "all" ? "" : whose, person: "" })}
          options={options(t, WHOSE)}
        />
        <SearchField
          label={t("Search tasks")}
          placeholder={t("Words, a client, #1042")}
          value={values.q}
          onChange={(q) => set({ q })}
        />
      </FilterRow>
      <Sheet>
        <div
          role="group"
          aria-label={t("Status")}
          className="flex gap-1 overflow-x-auto border-b px-2.5 py-2"
        >
          {[
            {
              value: "",
              label: t("tasks::Unfinished"),
              count: counts && UNFINISHED.reduce((sum, one) => sum + (counts[one] ?? 0), 0),
            },
            ...options(t, STATUSES).map((one) => ({ ...one, count: counts?.[one.value] })),
            {
              value: "all",
              label: t("tasks::All"),
              count: counts && Object.values(counts).reduce((sum, one) => sum + one, 0),
            },
          ].map(({ value, label, count }) => (
            <button
              key={value}
              type="button"
              aria-pressed={values.status === value}
              onClick={() => set({ status: value })}
              className={cn(
                "flex h-8 shrink-0 items-center gap-1.5 rounded-md px-2.5 text-sm font-semibold text-muted-foreground hover:bg-secondary hover:text-foreground pointer-coarse:h-10",
                values.status === value && "bg-secondary text-foreground",
              )}
            >
              {label}
              {count !== undefined && <span className="font-normal tabular-nums">{count}</span>}
            </button>
          ))}
        </div>
        {hasFailed(tasks) ? (
          <Problem error={tasks.error} retry={() => void tasks.refetch()} />
        ) : !tasks.data ? (
          <Loading rows={8} />
        ) : tasks.data.total === 0 ? (
          <Empty
            title={isFiltered ? t("No task fits") : t("Nothing to do")}
            action={
              isFiltered && (
                <Button
                  variant="outline"
                  onClick={() =>
                    set({
                      q: "",
                      whose: "",
                      status: "",
                      priority: "",
                      due: "",
                      team: "",
                      client: "",
                      person: "",
                    })
                  }
                >
                  {t("Clear the filters")}
                </Button>
              )
            }
          >
            {isFiltered
              ? t("Change the filters, or search for something else.")
              : t("New tasks appear here.")}
          </Empty>
        ) : (
          <>
            <TaskTable tasks={tasks.data.items} />
            <Pager total={tasks.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
          </>
        )}
      </Sheet>
    </Page>
  );
}
