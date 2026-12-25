import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import type { Plain, Speak } from "@/lib/speak";
import type { Document } from "@/types";

type Status = Document["status"];

const LAMPS: Record<Status, LampState> = {
  queued: "off",
  processing: "busy",
  ready: "done",
  failed: "failed",
};

const WORDS: Record<Status, Plain> = {
  queued: "document::Waiting to be read",
  processing: "document::Being read…",
  ready: "document::Ready",
  failed: "document::Could not be read",
};

export function DocumentStatus({ status }: { status: Status }) {
  const t = useT();
  return (
    <span className="inline-flex items-center gap-2 whitespace-nowrap">
      <Lamp state={LAMPS[status]} />
      {t(WORDS[status])}
    </span>
  );
}

/** Who can read it, and so also in whose answers the assistant may use it. */
export function readersOf(
  t: Speak,
  { team, client, min_role: role }: Pick<Document, "team" | "client" | "min_role">,
): string {
  if (role === "admin") return t("Administrators");
  if (role === "manager")
    return team
      ? t("Managers of {team}", { team: team.name })
      : client
        ? t("Managers of the client’s team")
        : t("Managers");
  return team
    ? t("Everybody in {team}", { team: team.name })
    : client
      ? t("Everybody in the client’s team")
      : t("Everybody");
}
