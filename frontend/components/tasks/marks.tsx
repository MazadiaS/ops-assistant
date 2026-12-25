import { ChevronDownIcon, ChevronsUpIcon, ChevronUpIcon } from "lucide-react";

import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import { TASK_PRIORITY, TASK_STATUS } from "@/lib/labels";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import type { TaskPriority, TaskStatus } from "@/types";

export const isOpenTask = (status: TaskStatus) => status !== "done" && status !== "cancelled";

const LAMPS: Record<TaskStatus, LampState> = {
  open: "off",
  in_progress: "on",
  waiting: "paused",
  done: "done",
  cancelled: "skipped",
};

export function StatusMark({ status }: { status: TaskStatus }) {
  const t = useT();
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <Lamp state={LAMPS[status]} />
      {t(TASK_STATUS[status])}
    </span>
  );
}

const ARROWS = { urgent: ChevronsUpIcon, high: ChevronUpIcon, normal: null, low: ChevronDownIcon };

export function PriorityMark({ priority }: { priority: TaskPriority }) {
  const t = useT();
  const Icon = ARROWS[priority];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 whitespace-nowrap",
        priority === "urgent" && "font-bold text-destructive",
        priority === "high" && "font-semibold",
        (priority === "normal" || priority === "low") && "text-muted-foreground",
      )}
    >
      {Icon ? (
        <Icon aria-hidden className="size-4" />
      ) : (
        <span aria-hidden className="w-4 text-center">
          ·
        </span>
      )}
      {t(TASK_PRIORITY[priority])}
    </span>
  );
}

export function DueMark({ due, status }: { due: string | null; status: TaskStatus }) {
  const time = useTime();
  if (!due) return <span className="text-muted-foreground">—</span>;
  if (!isOpenTask(status)) return <span className="text-muted-foreground">{time.date(due)}</span>;
  return (
    <span
      title={time.date(due)}
      className={cn("whitespace-nowrap", time.isLate(due) && "font-semibold text-destructive")}
    >
      {time.due(due)}
    </span>
  );
}
