import type { Plain, Speak } from "@/lib/speak";
import type {
  ClientStatus,
  DocumentKind,
  Permission,
  Role,
  RunStatus,
  TaskKind,
  TaskPriority,
  TaskStatus,
  Via,
} from "@/types";

/*
 * The words for everything the backend has a code for. They are the same ones the assistant uses.
 * To show one: t(TASK_STATUS[task.status])
 */

export const TASK_STATUS: Record<TaskStatus, Plain> = {
  open: "task::Open",
  in_progress: "task::In progress",
  waiting: "task::Waiting",
  done: "task::Done",
  cancelled: "task::Cancelled",
};

/** What still has to be done, whatever its state is. */
export const UNFINISHED: TaskStatus[] = ["open", "in_progress", "waiting"];

export const TASK_PRIORITY: Record<TaskPriority, Plain> = {
  urgent: "priority::Urgent",
  high: "priority::High",
  normal: "priority::Normal",
  low: "priority::Low",
};

export const TASK_KIND: Record<TaskKind, Plain> = {
  incident: "kind::Incident",
  request: "kind::Request",
  follow_up: "kind::Follow-up",
  internal: "kind::Internal",
};

export const CLIENT_STATUS: Record<ClientStatus, Plain> = {
  onboarding: "client::Onboarding",
  active: "client::Active",
  paused: "client::Paused",
  ended: "client::Ended",
};

export const DOCUMENT_KIND: Record<DocumentKind, Plain> = {
  runbook: "document::Runbook",
  policy: "document::Policy",
  guide: "document::Guide",
  client_notes: "document::Client notes",
};

export const RUN_STATUS: Record<RunStatus, Plain> = {
  queued: "run::Queued",
  running: "run::Running",
  succeeded: "run::Finished",
  failed: "run::Failed",
  cancelled: "run::Cancelled",
};

export const ROLE: Record<Role, Plain> = {
  support: "role::Support",
  manager: "role::Manager",
  admin: "role::Admin",
};

/** Whom something is for, from this role upwards. */
export const FROM_ROLE: Record<Role, Plain> = {
  support: "Everybody",
  manager: "Managers and administrators",
  admin: "Administrators",
};

export const PERMISSION: Record<Permission, Plain> = {
  off: "permission::Off",
  ask: "permission::Asks first",
  auto: "permission::On its own",
};

/** How something was done. Nothing the assistant does is shown as if the person had done it by hand. */
export const VIA: Record<Via, Plain> = {
  app: "via::in the app",
  chat: "via::by chat",
  voice: "via::by voice",
  workflow: "via::by a workflow",
  system: "via::automatically",
};

/** The names that next-themes has for them. */
export const THEME: Record<"system" | "light" | "dark", Plain> = {
  system: "theme::Like the device",
  light: "theme::Light",
  dark: "theme::Dark",
};

export const options = <Value extends string>(t: Speak, labels: Record<Value, Plain>) =>
  (Object.entries(labels) as [Value, Plain][]).map(([value, label]) => ({ value, label: t(label) }));
