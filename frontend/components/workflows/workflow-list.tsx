"use client";

import { PlayIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { How } from "@/components/activity/feed";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { Pager } from "@/components/pager";
import { PersonName } from "@/components/person";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { RunMark } from "@/components/workflows/marks";
import { StartWorkflow } from "@/components/workflows/start-workflow";
import { useFilters } from "@/lib/filters";
import { hasFailed, useRuns, useWorkflows } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { useTime } from "@/lib/time";
import type { WorkflowSummary } from "@/types";

const LIMIT = 20;

export function WorkflowList() {
  const t = useT();
  const { isAtLeast } = useSession();
  const workflows = useWorkflows();
  const [starting, setStarting] = useState<WorkflowSummary | null>(null);
  return (
    <Page wide>
      <PageHeader
        title={t("Workflows")}
        description={t(
          "Fixed sequences of steps for things that come up again and again. The assistant can start them, too.",
        )}
      />
      <Dialog open={starting !== null} onOpenChange={(open) => !open && setStarting(null)}>
        {starting && <StartWorkflow workflow={starting} />}
      </Dialog>
      {hasFailed(workflows) ? (
        <Problem error={workflows.error} retry={() => void workflows.refetch()} />
      ) : !workflows.data ? (
        <Loading rows={3} />
      ) : workflows.data.length === 0 ? (
        <Sheet>
          {isAtLeast("admin") ? (
            <Empty
              title={t("There is no workflow yet")}
              action={
                <Button asChild variant="outline">
                  <Link href="/admin/workflows">{t("Set one up")}</Link>
                </Button>
              }
            >
              {t("A good beginning is something that happens every month and always takes the same steps.")}
            </Empty>
          ) : (
            <Empty title={t("There is no workflow for you yet")}>
              {t("Your administrators can set some up.")}
            </Empty>
          )}
        </Sheet>
      ) : (
        <ul className="grid gap-3 md:grid-cols-2">
          {workflows.data.map((workflow) => (
            <li
              key={workflow.id}
              className="flex flex-wrap items-start gap-x-4 gap-y-3 rounded-lg border bg-card p-4"
            >
              <div className="grid flex-1 basis-44 gap-1">
                <h2 className="text-base">{workflow.name}</h2>
                <p className="text-sm text-muted-foreground">{workflow.description}</p>
              </div>
              <Button variant="outline" onClick={() => setStarting(workflow)}>
                <PlayIcon /> {t("Start")}
                <span className="sr-only"> {workflow.name}</span>
              </Button>
            </li>
          ))}
        </ul>
      )}
      <Runs />
    </Page>
  );
}

function Runs() {
  const t = useT();
  const time = useTime();
  const { offset, goTo } = useFilters([]);
  const runs = useRuns({ limit: LIMIT, offset });
  return (
    <Sheet>
      <SheetHeader title={t("What has run")} className="border-b" />
      {hasFailed(runs) ? (
        <Problem error={runs.error} retry={() => void runs.refetch()} />
      ) : !runs.data ? (
        <Loading rows={4} />
      ) : runs.data.total === 0 ? (
        <Empty title={t("Nothing yet")} className="py-8">
          {t("Every start appears here, with each of its steps.")}
        </Empty>
      ) : (
        <>
          <Table>
            <thead className="max-md:sr-only">
              <tr className="border-b">
                <Head>{t("Workflow")}</Head>
                <Head>{t("Client")}</Head>
                <Head>{t("Started by")}</Head>
                <Head>{t("When")}</Head>
                <Head>{t("State")}</Head>
              </tr>
            </thead>
            <tbody>
              {runs.data.items.map((run) => (
                <Row
                  key={run.id}
                  className="relative hover:bg-secondary/60 max-md:grid max-md:grid-cols-[1fr_auto] max-md:items-center max-md:gap-x-3 max-md:px-4 max-md:py-3"
                >
                  <Cell className="w-full max-w-0 max-md:w-auto max-md:max-w-none max-md:p-0 max-md:first:pl-0">
                    <Link
                      href={`/workflows/runs/${run.id}`}
                      className="block truncate font-semibold after:absolute after:inset-0"
                    >
                      {run.workflow_name}
                    </Link>
                    {run.about && <span className="block truncate text-xs">{run.about}</span>}
                    <span className="block truncate text-xs text-muted-foreground md:hidden">
                      {[run.client?.name, run.started_by.full_name, time.ago(run.created_at)]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                  </Cell>
                  <Cell className="whitespace-nowrap max-md:hidden">{run.client?.name ?? "—"}</Cell>
                  <Cell className="max-md:hidden">
                    <span className="flex items-center gap-2 whitespace-nowrap">
                      <PersonName person={run.started_by} />
                      <span className="text-xs text-muted-foreground">
                        <How via={run.via} />
                      </span>
                    </span>
                  </Cell>
                  <Cell className="whitespace-nowrap text-muted-foreground max-md:hidden">
                    {time.ago(run.created_at)}
                  </Cell>
                  <Cell className="max-md:p-0 max-md:last:pr-0">
                    <RunMark status={run.status} />
                  </Cell>
                </Row>
              ))}
            </tbody>
          </Table>
          <Pager total={runs.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
        </>
      )}
    </Sheet>
  );
}
