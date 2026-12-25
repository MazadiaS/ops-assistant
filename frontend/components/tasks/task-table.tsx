import Link from "next/link";

import { useT } from "@/components/language";
import { PersonName } from "@/components/person";
import { DueMark, isOpenTask, PriorityMark, StatusMark } from "@/components/tasks/marks";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { cn } from "@/lib/utils";
import type { TaskSummary } from "@/types";

/**
 * The whole row leads to the task. Only the title is a link, so that screen readers hear it once.
 * Where there is not enough room for columns, on a phone or next to something else, the title gets a line of its own.
 */
export function TaskTable({ tasks, withoutClient }: { tasks: TaskSummary[]; withoutClient?: boolean }) {
  const t = useT();
  return (
    <div className="@container">
      <Table>
        <thead className="@max-2xl:sr-only">
          <tr className="border-b">
            <Head>{t("Task")}</Head>
            <Head>{t("Priority")}</Head>
            <Head>{t("Due")}</Head>
            <Head>{t("Assigned to")}</Head>
            <Head>{t("Status")}</Head>
          </tr>
        </thead>
        <tbody>
          {tasks.map((task) => (
            <Row
              key={task.id}
              className="relative hover:bg-secondary/60 @max-2xl:block @max-2xl:px-4 @max-2xl:py-3"
            >
              <Cell className="w-full max-w-0 @max-2xl:block @max-2xl:w-auto @max-2xl:max-w-none @max-2xl:p-0 @max-2xl:first:pl-0">
                <Link
                  href={`/tasks/${task.number}`}
                  className={cn(
                    "block font-semibold after:absolute after:inset-0 @max-2xl:wrap-anywhere @2xl:truncate",
                    !isOpenTask(task.status) && "text-muted-foreground",
                  )}
                >
                  {task.title}
                </Link>
                <span className="block truncate text-xs text-muted-foreground">
                  <span className="tabular-nums">#{task.number}</span>
                  {" · "}
                  {withoutClient ? task.team.name : (task.client?.name ?? task.team.name)}
                </span>
              </Cell>
              <Cell className={SMALL}>
                <PriorityMark priority={task.priority} />
              </Cell>
              <Cell className={SMALL}>
                <DueMark due={task.due_on} status={task.status} />
              </Cell>
              <Cell className={cn(SMALL, "max-w-44")}>
                <PersonName person={task.assignee} />
              </Cell>
              <Cell className={SMALL}>
                <StatusMark status={task.status} />
              </Cell>
            </Row>
          ))}
        </tbody>
      </Table>
    </div>
  );
}

const SMALL =
  "@max-2xl:mt-1.5 @max-2xl:mr-4 @max-2xl:inline-block @max-2xl:p-0 @max-2xl:first:pl-0 @max-2xl:last:pr-0";
