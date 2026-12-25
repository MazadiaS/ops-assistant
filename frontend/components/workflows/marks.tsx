import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import { RUN_STATUS } from "@/lib/labels";
import type { Plain } from "@/lib/speak";
import type { Run, RunStatus } from "@/types";

const RUNS: Record<RunStatus, LampState> = {
  queued: "off",
  running: "busy",
  succeeded: "done",
  failed: "failed",
  cancelled: "skipped",
};

export function RunMark({ status }: { status: RunStatus }) {
  const t = useT();
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <Lamp state={RUNS[status]} />
      {t(RUN_STATUS[status])}
    </span>
  );
}

type StepStatus = Run["steps"][number]["status"];

export const STEPS: Record<StepStatus, { lamp: LampState; words: Plain }> = {
  pending: { lamp: "off", words: "step::Still to come" },
  running: { lamp: "busy", words: "step::Working…" },
  succeeded: { lamp: "done", words: "step::Done" },
  failed: { lamp: "failed", words: "step::Did not work" },
  skipped: { lamp: "skipped", words: "step::Left out" },
};
