"use client";

import { PlusIcon } from "lucide-react";
import Link from "next/link";

import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useWorkflowDefinitions } from "@/lib/admin";
import { hasFailed } from "@/lib/queries";
import type { Plain } from "@/lib/speak";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import type { Role } from "@/types";

const WHO: Record<Role, Plain> = { support: "Everybody", manager: "Managers", admin: "Administrators" };

export function AdminWorkflows() {
  const t = useT();
  const workflows = useWorkflowDefinitions();
  const time = useTime();
  return (
    <Page wide>
      <PageHeader
        title={t("Workflows")}
        description={t("Fixed sequences of steps that people, or the assistant for them, can start.")}
        actions={
          <Button asChild>
            <Link href="/admin/workflows/new">
              <PlusIcon /> {t("New workflow")}
            </Link>
          </Button>
        }
      />
      <Sheet>
        {hasFailed(workflows) ? (
          <Problem error={workflows.error} retry={() => void workflows.refetch()} />
        ) : !workflows.data ? (
          <Loading rows={4} />
        ) : workflows.data.length === 0 ? (
          <Empty title={t("No workflows yet")}>
            {t("A good beginning is something that happens every month and always takes the same steps.")}
          </Empty>
        ) : (
          <Table>
            <thead className="max-md:sr-only">
              <tr className="border-b">
                <Head>{t("Workflow")}</Head>
                <Head>{t("Who may start it")}</Head>
                <Head className="text-right">{t("In 30 days")}</Head>
                <Head className="text-right">{t("Failed")}</Head>
                <Head>{t("Changed")}</Head>
              </tr>
            </thead>
            <tbody>
              {workflows.data.map((one) => (
                <Row
                  key={one.id}
                  className={cn(
                    "relative hover:bg-secondary/60 max-md:grid max-md:px-4 max-md:py-3",
                    !one.is_active && "text-muted-foreground",
                  )}
                >
                  <Cell className="w-full max-w-0 max-md:w-auto max-md:max-w-none max-md:p-0 max-md:first:pl-0">
                    <Link
                      href={`/admin/workflows/${one.id}`}
                      className="font-semibold after:absolute after:inset-0"
                    >
                      {one.name}
                    </Link>
                    {!one.is_active && <span> {t("(switched off)")}</span>}
                    <span className="block truncate text-xs text-muted-foreground">
                      {t("{count} step | {count} steps", { count: one.steps.length })}. {one.description}
                    </span>
                  </Cell>
                  <Cell className="whitespace-nowrap max-md:hidden">
                    {[t(WHO[one.min_role]), one.team?.name].filter(Boolean).join(", ")}
                  </Cell>
                  <Cell className="text-right tabular-nums max-md:hidden">
                    {one.runs_last_30_days || "—"}
                  </Cell>
                  <Cell
                    className={cn(
                      "text-right tabular-nums max-md:hidden",
                      one.failed_last_30_days > 0 && "font-semibold text-destructive",
                    )}
                  >
                    {one.failed_last_30_days || "—"}
                  </Cell>
                  <Cell className="whitespace-nowrap text-muted-foreground max-md:hidden">
                    {time.ago(one.updated_at)}
                  </Cell>
                </Row>
              ))}
            </tbody>
          </Table>
        )}
      </Sheet>
    </Page>
  );
}
