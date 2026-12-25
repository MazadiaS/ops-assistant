"use client";

import { useQueryClient } from "@tanstack/react-query";
import { CheckIcon, PencilIcon } from "lucide-react";
import Link from "next/link";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";

import { Feed, How } from "@/components/activity/feed";
import { AskButton } from "@/components/ask-button";
import { useT } from "@/components/language";
import { Markdown } from "@/components/markdown";
import {
  FormError,
  FromBefore,
  Loading,
  Overtaken,
  Page,
  PageHeader,
  Problem,
  Sheet,
  ShowMore,
} from "@/components/page";
import { Avatar } from "@/components/person";
import { ClientPicker, PersonPicker, TeamSelect } from "@/components/pickers";
import { DueMark, isOpenTask } from "@/components/tasks/marks";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api-client";
import { changed } from "@/lib/changes";
import { useChanges, useOutgoing } from "@/lib/drafts";
import { focusSoon } from "@/lib/focus";
import { useIsReady, useJustNow, useMediaQuery } from "@/lib/hooks";
import { options, TASK_KIND, TASK_PRIORITY, TASK_STATUS } from "@/lib/labels";
import { hasFailed, useActivity, useSaving, useTask } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { useTime } from "@/lib/time";
import { useTitle } from "@/lib/title";
import { LONGEST, tooLong } from "@/lib/validation";
import type { Comment, Task, TaskKind, TaskPriority, TaskStatus, TaskUpdate } from "@/types";

const AFFECTED = ["tasks", "task", "client", "clients", "activity"];
const EDIT = "edit-task";

export function TaskPage({ number }: { number: number }) {
  const t = useT();
  const task = useTask(number);
  if (hasFailed(task))
    return (
      <Page>
        <PageHeader title={t("Task #{number}", { number })} back={{ href: "/tasks", label: t("Tasks") }} />
        <Problem error={task.error} retry={() => void task.refetch()} />
      </Page>
    );
  if (!task.data) return <Loading className="mx-auto max-w-5xl pt-10" />;
  return <Details task={task.data} />;
}

function useUpdate(task: Task, onSuccess?: () => void) {
  return useSaving(
    (body: TaskUpdate) =>
      unwrap(api.PATCH("/api/v1/tasks/{task_id}", { params: { path: { task_id: task.id } }, body })),
    AFFECTED,
    { onSuccess },
  );
}

/** The text of a task, while somebody is changing it. */
const useText = ({ id, title, description }: Task) => useChanges(`task/${id}/text`, { title, description });

function Details({ task }: { task: Task }) {
  const t = useT();
  // What somebody has begun is open again when they come back.
  const [isEditing, setEditing] = useState(useText(task).isChanged);
  const isWide = useMediaQuery("(min-width: 1024px)");
  useTitle(`#${task.number} ${task.title}`);
  return (
    <Page className="max-w-6xl">
      <PageHeader
        back={{ href: "/tasks", label: t("Tasks") }}
        title={
          <>
            <span className="font-normal text-muted-foreground tabular-nums">#{task.number}</span>{" "}
            {task.title}
          </>
        }
        actions={
          <>
            <AskButton
              question={t("Summarize task #{number}, and tell me what should happen next.", {
                number: task.number,
              })}
            >
              {t("Ask about it")}
            </AskButton>
            {/* It stays in its place, so that nothing jumps, and the keyboard finds back to it. */}
            <Button
              id={EDIT}
              variant="outline"
              aria-disabled={isEditing}
              onClick={() => !isEditing && setEditing(true)}
            >
              <PencilIcon /> {t("Edit")}
            </Button>
          </>
        }
      />
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_19rem] lg:grid-rows-[auto_1fr]">
        {isEditing ? (
          <EditText
            task={task}
            onDone={() => {
              setEditing(false);
              focusSoon(EDIT);
            }}
          />
        ) : task.description ? (
          <Markdown>{task.description}</Markdown>
        ) : (
          <p className="text-muted-foreground">{t("Nobody has written any details.")}</p>
        )}
        <aside className="grid gap-6 lg:col-start-2 lg:row-span-2 lg:row-start-1">
          <Properties task={task} />
          {isWide && <History taskId={task.id} />}
        </aside>
        <Comments task={task} />
        {!isWide && <History taskId={task.id} isFolded />}
      </div>
    </Page>
  );
}

function EditText({ task, onDone }: { task: Task; onDone: () => void }) {
  const t = useT();
  const { value, isChanged, isOvertaken, change, forget } = useText(task);
  const [isFromBefore] = useState(isChanged);
  const update = useUpdate(task, forget);
  const problem = tooLong(t, value.description, "description");
  const canSave = value.title.trim() !== "" && !problem && !update.isPending;
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        const text = { title: value.title.trim(), description: value.description.trim() };
        if (canSave)
          update.mutate(changed({ title: task.title, description: task.description }, text), {
            onSuccess: onDone,
          });
      }}
      className="grid gap-4"
    >
      {isFromBefore && isChanged && <FromBefore />}
      <Field label={t("What is it about?")}>
        {(control) => (
          <Input
            autoFocus={!isFromBefore}
            maxLength={LONGEST.title}
            value={value.title}
            readOnly={update.isPending}
            onChange={(event) => change({ title: event.target.value })}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Details")} error={problem}>
        {(control) => (
          <Textarea
            value={value.description}
            readOnly={update.isPending}
            onChange={(event) => change({ description: event.target.value })}
            className="min-h-40"
            {...control}
          />
        )}
      </Field>
      {isOvertaken && !update.isPending && <Overtaken />}
      <div className="flex gap-2">
        <Button type="submit" aria-disabled={!canSave}>
          {update.isPending ? t("Saving…") : t("Save")}
        </Button>
        <Button
          variant="ghost"
          onClick={() => {
            forget();
            onDone();
          }}
        >
          {t("Cancel")}
        </Button>
      </div>
    </form>
  );
}

function Properties({ task }: { task: Task }) {
  const t = useT();
  const update = useUpdate(task);
  const isSaved = useJustNow(update.isSuccess ? update.submittedAt : 0);
  const time = useTime();
  const client = task.client && { id: task.client.id, name: task.client.name };
  const assignee = task.assignee && { id: task.assignee.id, name: task.assignee.full_name };
  return (
    <Sheet aria-label={t("Properties")} className="grid grid-cols-2 gap-3 p-4 lg:grid-cols-1">
      <Property label={t("Status")}>
        {(id) => (
          <Select
            id={id}
            value={task.status}
            onChange={(status) => update.mutate({ status: status as TaskStatus })}
            options={options(t, TASK_STATUS)}
          />
        )}
      </Property>
      <Property label={t("Assigned to")}>
        {(id) => (
          <PersonPicker
            id={id}
            value={assignee}
            onChange={(person) => update.mutate({ assignee_id: person?.id ?? null })}
          />
        )}
      </Property>
      <Property label={t("Priority")}>
        {(id) => (
          <Select
            id={id}
            value={task.priority}
            onChange={(priority) => update.mutate({ priority: priority as TaskPriority })}
            options={options(t, TASK_PRIORITY)}
          />
        )}
      </Property>
      <Property label={t("Due")}>
        {(id) => (
          <>
            <DateField id={id} value={task.due_on} onChange={(due) => update.mutateAsync({ due_on: due })} />
            {task.due_on && isOpenTask(task.status) && (
              <p className="text-xs">
                <DueMark due={task.due_on} status={task.status} />
              </p>
            )}
          </>
        )}
      </Property>
      <Property label={t("Client")}>
        {(id) => (
          <>
            <ClientPicker
              id={id}
              value={client}
              onChange={(one) => update.mutate({ client_id: one?.id ?? null })}
            />
            {task.client && (
              <Link
                href={`/clients/${task.client.id}`}
                className="w-fit rounded-xs text-xs font-semibold text-primary hover:underline"
              >
                {t("Open the client")}
              </Link>
            )}
          </>
        )}
      </Property>
      <Property label={t("Team")}>
        {(id) => (
          <TeamSelect
            id={id}
            value={task.team.id}
            onChange={(team) => team && update.mutate({ team_id: team })}
          />
        )}
      </Property>
      <Property label={t("Kind")}>
        {(id) => (
          <Select
            id={id}
            value={task.kind}
            onChange={(kind) => update.mutate({ kind: kind as TaskKind })}
            options={options(t, TASK_KIND)}
          />
        )}
      </Property>
      <FormError error={update.error} className="col-span-full" />
      <p className="relative col-span-full border-t pt-3 text-xs text-muted-foreground">
        <span
          role="status"
          className="absolute -top-px right-0 flex -translate-y-1/2 items-center gap-1 bg-card pl-2 text-foreground"
        >
          {isSaved && (
            <>
              <CheckIcon aria-hidden className="size-3.5" /> {t("Saved")}
            </>
          )}
        </span>
        {task.created_by
          ? t.rich("Created {time} for {name} {via}", {
              time: time.full(task.created_at),
              name: task.created_by.full_name,
              via: <How via={task.created_via} />,
            })
          : t.rich("Created {time} {via}", {
              time: time.full(task.created_at),
              via: <How via={task.created_via} />,
            })}
        {task.closed_at && (
          <span className="block">{t("Closed {time}", { time: time.full(task.closed_at) })}</span>
        )}
      </p>
    </Sheet>
  );
}

/** Somebody who types the year 2027 passes through 0002, 0020 and 0202. */
const isFinished = (day: string) => day >= "2000";
/** The calendar of a phone may stay open for another try. */
const PAUSE_MS = 700;
/** The keys that write into a date. All others open the calendar, or lead somewhere else. */
const WRITES = /^(\d|ArrowUp|ArrowDown|Backspace|Delete)$/;

/**
 * A date from the calendar is saved at once. One that is typed passes through many other dates on its way,
 * so it only counts with Enter, or when the field is left.
 */
function DateField({
  id,
  value,
  onChange,
}: {
  id: string;
  value: string | null;
  onChange: (day: string | null) => Promise<unknown>;
}) {
  const field = useRef<HTMLInputElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const isTyped = useRef(false);
  const isTouched = useRef(false);

  // The field has a state of its own, or half a date would disappear. News from the server wait until it is left.
  const reset = useCallback(() => {
    if (field.current) field.current.value = value ?? "";
  }, [value]);
  useEffect(() => {
    if (!isTouched.current) reset();
  }, [reset]);
  useEffect(() => () => clearTimeout(timer.current), []);

  function finish() {
    clearTimeout(timer.current);
    const { value: day, validity } = field.current!;
    const isDate = !validity.badInput && (!day || isFinished(day));
    if (isTouched.current && isDate && (day || null) !== value) onChange(day || null).catch(reset);
    // Half a date is none.
    else reset();
    isTouched.current = isTyped.current = false;
  }
  return (
    <Input
      ref={field}
      id={id}
      type="date"
      defaultValue={value ?? ""}
      onKeyDown={(event) => {
        if (event.key === "Enter") finish();
        else if (WRITES.test(event.key) && !event.altKey) isTyped.current = true;
      }}
      onChange={() => {
        isTouched.current = true;
        clearTimeout(timer.current);
        if (!isTyped.current) timer.current = setTimeout(finish, PAUSE_MS);
      }}
      onBlur={finish}
    />
  );
}

function Property({ label, children }: { label: string; children: (id: string) => ReactNode }) {
  const id = useId();
  return (
    <div className="grid min-w-0 content-start gap-1">
      <label htmlFor={id} className="w-fit text-xs text-muted-foreground">
        {label}
      </label>
      {children(id)}
    </div>
  );
}

function Comments({ task }: { task: Task }) {
  const t = useT();
  const queries = useQueryClient();
  const { me } = useSession();
  const isReady = useIsReady();
  const { text, change, take, giveBack } = useOutgoing(`task/${task.id}/comment`);
  const add = useSaving(
    (body: string) =>
      unwrap(
        api.POST("/api/v1/tasks/{task_id}/comments", {
          params: { path: { task_id: task.id } },
          body: { body },
        }),
      ),
    ["activity"],
    {
      // It is on its way until it can be read in the list.
      onSuccess: () => queries.invalidateQueries({ queryKey: ["task", task.number] }),
      onError: (_, sent) => giveBack(sent),
    },
  );
  const problem = tooLong(t, text, "comment");
  const canSend = isReady && text.trim() !== "" && !problem && !add.isPending;
  return (
    <section aria-labelledby="comments" className="grid gap-4">
      <h2 id="comments" className="text-base">
        {t("Comments")}
      </h2>
      {(task.comments.length > 0 || add.isPending) && (
        <ol className="grid gap-4">
          {task.comments.map((comment) => (
            <OneComment key={comment.id} task={task} comment={comment} />
          ))}
          {add.isPending && (
            <li className="flex items-start gap-3 text-muted-foreground">
              <Avatar name={me.user.full_name} className="mt-0.5 size-7" />
              <div className="grid min-w-0 flex-1 gap-1">
                <p className="flex min-h-7 items-center text-sm">{t("Sending…")}</p>
                <Markdown>{add.variables}</Markdown>
              </div>
            </li>
          )}
        </ol>
      )}
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (canSend) add.mutate(take());
        }}
        className="grid justify-items-start gap-2"
      >
        <Textarea
          aria-label={t("Your comment")}
          aria-invalid={problem ? true : undefined}
          placeholder={t("What is new?")}
          value={text}
          onChange={(event) => change(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && (event.metaKey || event.ctrlKey))
              event.currentTarget.form?.requestSubmit();
          }}
        />
        {problem && (
          <p role="alert" className="text-sm text-destructive">
            {problem}
          </p>
        )}
        <Button type="submit" variant="outline" aria-disabled={!canSend}>
          {t("Add comment")}
        </Button>
      </form>
    </section>
  );
}

/** A comment, while its author is correcting it. */
const useCorrection = ({ id, body }: Comment) => useChanges(`comment/${id}`, { body });

function OneComment({ task, comment }: { task: Task; comment: Comment }) {
  const t = useT();
  const time = useTime();
  const { me } = useSession();
  const [isEditing, setEditing] = useState(useCorrection(comment).isChanged);
  const button = useId();
  return (
    <li className="flex items-start gap-3">
      <Avatar name={comment.author?.full_name ?? "?"} className="mt-0.5 size-7" />
      <div className="grid min-w-0 flex-1 gap-1">
        <div className="flex min-h-7 flex-wrap items-center gap-x-1.5 text-sm">
          <strong>{comment.author?.full_name ?? t("Somebody who has left")}</strong>
          <span className="text-xs text-muted-foreground" title={time.full(comment.created_at)}>
            {time.ago(comment.created_at)}
          </span>
          <span className="text-xs text-muted-foreground">
            <How via={comment.created_via} />
          </span>
          {comment.edited_at && (
            <span
              className="text-xs text-muted-foreground"
              title={t("Last changed {time}", { time: time.full(comment.edited_at) })}
            >
              {t("(edited)")}
            </span>
          )}
          {comment.author?.id === me.user.id && (
            <Button
              id={button}
              variant="ghost"
              size="icon-sm"
              aria-label={t("Edit your comment")}
              title={t("Edit")}
              aria-disabled={isEditing}
              onClick={() => !isEditing && setEditing(true)}
              className="ml-auto text-muted-foreground"
            >
              <PencilIcon />
            </Button>
          )}
        </div>
        {isEditing ? (
          <EditComment
            task={task}
            comment={comment}
            onDone={() => {
              setEditing(false);
              focusSoon(button);
            }}
          />
        ) : (
          <Markdown>{comment.body}</Markdown>
        )}
      </div>
    </li>
  );
}

function EditComment({ task, comment, onDone }: { task: Task; comment: Comment; onDone: () => void }) {
  const t = useT();
  const {
    value: { body: text },
    isChanged,
    change,
    forget,
  } = useCorrection(comment);
  const [isFromBefore] = useState(isChanged);
  const problem = tooLong(t, text, "comment");
  const save = useSaving(
    (body: string) =>
      unwrap(
        api.PUT("/api/v1/tasks/{task_id}/comments/{comment_id}", {
          params: { path: { task_id: task.id, comment_id: comment.id } },
          body: { body },
        }),
      ),
    ["task", "activity"],
    { meta: { quiet: true }, onSuccess: forget },
  );
  const canSave = text.trim() !== "" && !problem && !save.isPending;
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault();
        if (canSave) save.mutate(text.trim(), { onSuccess: onDone });
      }}
      className="grid justify-items-start gap-2"
    >
      {isFromBefore && isChanged && <FromBefore />}
      <Textarea
        autoFocus={!isFromBefore}
        aria-label={t("Your comment, corrected")}
        aria-invalid={problem ? true : undefined}
        value={text}
        readOnly={save.isPending}
        onChange={(event) => change({ body: event.target.value })}
        onKeyDown={(event) => {
          // A wrong key must not cost anything. To throw changes away, there is a button.
          if (event.key === "Escape" && !isChanged) onDone();
          if (event.key === "Enter" && (event.metaKey || event.ctrlKey))
            event.currentTarget.form?.requestSubmit();
        }}
      />
      {problem && (
        <p role="alert" className="text-sm text-destructive">
          {problem}
        </p>
      )}
      <FormError error={save.error} />
      <div className="flex gap-2">
        <Button type="submit" size="sm" aria-disabled={!canSave}>
          {t("Save")}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => {
            forget();
            onDone();
          }}
        >
          {t("Cancel")}
        </Button>
      </div>
    </form>
  );
}

function History({ taskId, isFolded }: { taskId: string; isFolded?: boolean }) {
  const t = useT();
  const activity = useActivity({ entity_type: "task", entity_id: taskId });
  if (!activity.data?.entries.length) return null;
  const list = (
    <>
      <Feed entries={activity.data.entries} isPlain />
      <ShowMore pages={activity}>{t("Show older entries")}</ShowMore>
    </>
  );
  // On a phone it comes last, and only for those who want to know.
  if (isFolded)
    return (
      <details className="group grid gap-2">
        <summary className="w-fit rounded-xs py-1.5 font-semibold marker:content-none [&::-webkit-details-marker]:hidden">
          <span aria-hidden className="mr-1.5 inline-block transition-transform group-open:rotate-90">
            ›
          </span>
          {t("What happened")}
        </summary>
        {list}
      </details>
    );
  return (
    <section aria-labelledby="history" className="grid gap-2">
      <h2 id="history" className="text-sm">
        {t("What happened")}
      </h2>
      {list}
    </section>
  );
}
