"use client";

import { RotateCwIcon, SquareIcon } from "lucide-react";

import { How } from "@/components/activity/feed";
import { Lamp } from "@/components/lamp";
import { useT } from "@/components/language";
import { AppLink } from "@/components/link-chip";
import { Facts, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { RunMark, STEPS } from "@/components/workflows/marks";
import { api, unwrap } from "@/lib/api-client";
import { isPage, kindOfLink, type LinkKind } from "@/lib/links";
import { hasFailed, useSaving, useWorkflowRun } from "@/lib/queries";
import type { Plain, Speak } from "@/lib/speak";
import { useTime } from "@/lib/time";
import { useTitle } from "@/lib/title";
import type { Run, RunInput } from "@/types";

export function RunPage({ id }: { id: string }) {
  const t = useT();
  const run = useWorkflowRun(id);
  if (hasFailed(run))
    return (
      <Page>
        <PageHeader title={t("Workflow")} back={{ href: "/workflows", label: t("Workflows") }} />
        <Problem error={run.error} retry={() => void run.refetch()} />
      </Page>
    );
  if (!run.data) return <Loading className="mx-auto max-w-4xl pt-10" />;
  return <Details run={run.data} />;
}

/** Where a step leads to. A task has its number in the address. */
function nameOf(t: Speak, href: string): string {
  const kind = kindOfLink(href);
  return kind === "task" ? t("Task #{number}", { number: href.split("/").at(-1)! }) : t(TARGETS[kind]);
}

const TARGETS: Record<Exclude<LinkKind, "task">, Plain> = {
  client: "Open the client",
  document: "Open the document",
  run: "Open the other workflow",
  page: "button::Open",
};

type Named = { id: string; name: string };

function Given({ input }: { input: RunInput }) {
  const t = useT();
  const time = useTime();
  const { type, value } = input;
  if (type === "client") {
    const { id, name } = value as Named;
    return <AppLink href={`/clients/${id}`}>{name}</AppLink>;
  }
  if (type === "person") return (value as Named).name;
  if (type === "date") return time.date(String(value));
  return typeof value === "number" ? t.number(value) : String(value);
}

const durationOf = (t: Speak, from: string | null, to: string | null) =>
  from && to ? t.took(Date.parse(to) - Date.parse(from)) : null;

function Details({ run }: { run: Run }) {
  const t = useT();
  const time = useTime();
  useTitle(run.workflow_name);
  const inputs = Object.values(run.inputs)
    // The client of the run stands above them already.
    .filter(({ type, value }) => type !== "client" || (value as Named).id !== run.client?.id)
    .sort((a, b) => a.position - b.position);
  const path = { run_id: run.id };
  const cancel = useSaving(
    () => unwrap(api.POST("/api/v1/workflows/runs/{run_id}/cancel", { params: { path } })),
    ["run", "runs"],
  );
  const again = useSaving(
    () => unwrap(api.POST("/api/v1/workflows/runs/{run_id}/retry", { params: { path } })),
    ["run", "runs"],
  );
  return (
    <Page>
      <PageHeader
        back={{ href: "/workflows", label: t("Workflows") }}
        title={run.workflow_name}
        description={<RunMark status={run.status} />}
        actions={
          <>
            {run.can_retry && (
              <Button aria-disabled={again.isPending} onClick={() => again.mutate(undefined)}>
                <RotateCwIcon /> {t("Go on from the failed step")}
              </Button>
            )}
            {run.can_cancel && (
              <Button
                variant="outline"
                aria-disabled={cancel.isPending}
                onClick={() => cancel.mutate(undefined)}
              >
                <SquareIcon className="fill-current" /> {t("button::Stop")}
              </Button>
            )}
          </>
        }
      />
      {run.error && (
        <p role="status" className="rounded-md bg-destructive/10 px-3 py-2 text-sm text-destructive">
          {run.error}
        </p>
      )}
      <Sheet>
        <SheetHeader title={t("Steps")} className="border-b" />
        <ol className="px-4 py-2">
          {run.steps.map((step) => {
            const { lamp, words } = STEPS[step.status];
            return (
              <li
                key={step.position}
                className="flex items-start gap-3 border-b py-2.5 text-sm last:border-b-0"
              >
                <Lamp state={lamp} className="mt-[0.2rem]" />
                <div className="grid min-w-0 flex-1 gap-0.5">
                  <p className="font-semibold wrap-anywhere">{step.label}</p>
                  <p className="text-muted-foreground wrap-anywhere">
                    {step.error ? (
                      <span className="text-destructive">{step.error}</span>
                    ) : (
                      (step.summary ?? t(words))
                    )}
                    {step.attempts > 1 && ` ${t("(attempt {number})", { number: step.attempts })}`}
                  </p>
                  {step.link && isPage(step.link) && (
                    <p>
                      <AppLink href={step.link}>{nameOf(t, step.link)}</AppLink>
                    </p>
                  )}
                </div>
                <span className="font-mono text-xs leading-5 text-muted-foreground">
                  {durationOf(t, step.started_at, step.finished_at)}
                </span>
              </li>
            );
          })}
        </ol>
      </Sheet>
      <Sheet className="grid gap-4 p-4">
        <Facts
          className="grid-cols-2 sm:grid-cols-4"
          items={[
            [
              t("Started by"),
              <span key="by">
                {run.started_by.full_name} <How via={run.via} />
              </span>,
            ],
            [t("Started"), time.full(run.created_at)],
            [t("run::Took"), durationOf(t, run.created_at, run.finished_at)],
            [
              t("Client"),
              run.client && (
                <AppLink key="client" href={`/clients/${run.client.id}`}>
                  {run.client.name}
                </AppLink>
              ),
            ],
          ]}
        />
        {inputs.length > 0 && (
          <Facts
            className="border-t pt-4 sm:grid-cols-2"
            items={inputs.map((input) => [input.label, <Given key={input.position} input={input} />])}
          />
        )}
      </Sheet>
    </Page>
  );
}
