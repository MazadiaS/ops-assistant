"use client";

import { PlusIcon, XIcon } from "lucide-react";
import { useState } from "react";

import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import { Empty, FormError, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { PersonName } from "@/components/person";
import { PersonPicker } from "@/components/pickers";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogBody,
  DialogClose,
  DialogContent,
  DialogFooter,
  DialogTrigger,
} from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { useToolMatrix } from "@/lib/admin";
import { api, unwrap } from "@/lib/api-client";
import { PERMISSION, ROLE } from "@/lib/labels";
import { notify } from "@/lib/notify";
import { hasFailed, useSaving } from "@/lib/queries";
import type { Plain, Speak } from "@/lib/speak";
import { useTime } from "@/lib/time";
import type { Permission, PolicyException, PolicyMatrix, Role } from "@/types";

type Tool = PolicyMatrix["tools"][number];

const ROLES: Role[] = ["support", "manager", "admin"];
const LAMPS: Record<Permission, LampState> = { off: "off", ask: "wait", auto: "done" };
const MEANING: Record<Permission, Plain> = {
  off: "The assistant cannot do this. It says so if somebody asks for it.",
  ask: "It prepares everything, and the person approves or declines.",
  auto: "It goes ahead without asking.",
};
const CHOICES: Permission[] = ["off", "ask", "auto"];

const choicesIn = (t: Speak) =>
  CHOICES.map((value) => ({
    value,
    label: t(PERMISSION[value]),
    icon: <Lamp state={LAMPS[value]} />,
  }));

const AFFECTED = ["tools", "status", "audit"];

export function Permissions() {
  const t = useT();
  const matrix = useToolMatrix();
  return (
    <Page wide>
      <PageHeader
        title={t("Permissions")}
        description={t(
          "What the assistant may do for whom. What somebody can see and change at all depends on their role and their teams, and the assistant never gets any further than that person.",
        )}
      />
      <dl className="grid gap-x-8 gap-y-2 text-sm sm:grid-cols-3">
        {choicesIn(t).map(({ value, label, icon }) => (
          <div key={value} className="grid grid-cols-[auto_1fr] content-start gap-x-2 gap-y-0.5">
            <dt className="col-span-2 grid grid-cols-subgrid items-center font-semibold">
              {icon} {label}
            </dt>
            <dd className="col-start-2 text-muted-foreground">{t(MEANING[value])}</dd>
          </div>
        ))}
      </dl>
      {hasFailed(matrix) ? (
        <Problem error={matrix.error} retry={() => void matrix.refetch()} />
      ) : !matrix.data ? (
        <Loading rows={8} />
      ) : (
        <>
          <Tools title={t("Changes something")} tools={matrix.data.tools.filter(({ writes }) => writes)} />
          <Tools
            title={t("Only looks something up")}
            tools={matrix.data.tools.filter(({ writes }) => !writes)}
          />
          <Exceptions matrix={matrix.data} />
        </>
      )}
    </Page>
  );
}

function Tools({ title, tools }: { title: string; tools: Tool[] }) {
  const t = useT();
  return (
    <Sheet>
      <SheetHeader title={title} />
      <div role="table" aria-label={title} className="text-sm">
        <div
          role="row"
          className="grid border-y text-xs font-semibold text-muted-foreground max-md:hidden md:grid-cols-[1fr_repeat(3,11rem)]"
        >
          <span role="columnheader" className="px-4 py-2">
            {t("Action")}
          </span>
          {ROLES.map((role) => (
            <span key={role} role="columnheader" className="px-2 py-2">
              {t(ROLE[role])}
            </span>
          ))}
        </div>
        {tools.map((tool) => (
          <div
            key={tool.name}
            role="row"
            className="grid items-center border-b py-2.5 last:border-b-0 max-md:grid-cols-3 max-md:items-end max-md:gap-2 max-md:px-4 max-md:py-3 md:grid-cols-[1fr_repeat(3,11rem)]"
          >
            <span role="rowheader" className="grid min-w-0 max-md:col-span-3 md:px-4">
              <span className="font-semibold">{tool.title}</span>
              <span className="text-xs text-muted-foreground">{tool.about}</span>
            </span>
            {ROLES.map((role) => (
              <span key={role} role="cell" className="grid gap-1 md:px-2">
                <span aria-hidden className="text-xs text-muted-foreground md:hidden">
                  {t(ROLE[role])}
                </span>
                <PolicySelect tool={tool} role={role} />
              </span>
            ))}
          </div>
        ))}
      </div>
    </Sheet>
  );
}

function PolicySelect({ tool, role }: { tool: Tool; role: Role }) {
  const t = useT();
  const now = tool.permissions[role]!;
  const set = useSaving(
    (permission: Permission) =>
      unwrap(
        api.PUT("/api/v1/admin/tools/{tool_name}/roles/{role}", {
          params: { path: { tool_name: tool.name, role } },
          body: { permission },
        }),
      ),
    AFFECTED,
  );
  return (
    <Select
      aria-label={`${tool.title}, ${t(ROLE[role])}`}
      // What was chosen just now is shown at once, and comes back if the server refuses.
      value={set.isPending ? set.variables : now}
      onChange={(permission) =>
        set.mutate(permission as Permission, {
          // It counts at once and for many people, and a list is easy to touch by accident.
          onSuccess: () =>
            notify.success(`${tool.title}, ${t(ROLE[role])}: ${t(PERMISSION[permission as Permission])}`, {
              id: `${tool.name}/${role}`,
              action: { label: t("Undo"), onClick: () => set.mutate(now) },
            }),
        })
      }
      options={choicesIn(t)}
      // Three next to each other on a phone. On a small one, the words are more important than the lamp.
      className="max-md:gap-1 max-md:px-1.5 max-md:text-xs max-md:pointer-coarse:text-xs max-md:[&>svg]:hidden max-[25rem]:[&>span>svg]:hidden"
    />
  );
}

function Exceptions({ matrix: { tools, exceptions } }: { matrix: PolicyMatrix }) {
  const t = useT();
  const time = useTime();
  const [isAdding, setAdding] = useState(false);
  const put = useSaving(putException, AFFECTED);
  const remove = useSaving(
    ({ tool_name, user }: PolicyException) =>
      unwrap(
        api.DELETE("/api/v1/admin/tools/{tool_name}/people/{user_id}", {
          params: { path: { tool_name, user_id: user.id } },
        }),
      ),
    AFFECTED,
    {
      onSuccess: (_, one) =>
        notify.success(t("{name} has no exception for this anymore.", { name: one.user.full_name }), {
          action: { label: t("Undo"), onClick: () => put.mutate(one) },
        }),
    },
  );
  return (
    <Sheet>
      <SheetHeader
        title={t("Exceptions")}
        description={t("For one person, instead of what applies to their role.")}
        actions={
          <Dialog open={isAdding} onOpenChange={setAdding}>
            <DialogTrigger asChild>
              <Button variant="outline" size="sm">
                <PlusIcon /> {t("button::Add")}
              </Button>
            </DialogTrigger>
            <NewException tools={tools} onDone={() => setAdding(false)} />
          </Dialog>
        }
        className="border-b"
      />
      {exceptions.length === 0 ? (
        <Empty title={t("No exceptions")} className="py-8">
          {t("What applies to a role applies to everybody who has it.")}
        </Empty>
      ) : (
        <ul>
          {exceptions.map((one) => {
            const title = tools.find(({ name }) => name === one.tool_name)?.title ?? one.tool_name;
            return (
              <li
                key={`${one.tool_name}/${one.user.id}`}
                className="flex items-center gap-3 border-b px-4 py-2.5 text-sm last:border-b-0"
              >
                <div className="grid min-w-0 flex-1 gap-x-4 gap-y-1 sm:grid-cols-[13rem_1fr] sm:items-center">
                  <PersonName person={one.user} />
                  <div className="grid gap-0.5">
                    <p className="flex flex-wrap items-center gap-x-2">
                      <strong>{title}</strong>
                      <span className="inline-flex items-center gap-1.5">
                        <Lamp state={LAMPS[one.permission]} /> {t(PERMISSION[one.permission])}
                      </span>
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {[one.reason, t("since {date}", { date: time.date(time.dayOf(one.created_at)) })]
                        .filter(Boolean)
                        .join(", ")}
                    </p>
                  </div>
                </div>
                <Button
                  variant="ghost"
                  size="icon-sm"
                  aria-label={t("Remove the exception for {name}: {title}", {
                    name: one.user.full_name,
                    title,
                  })}
                  aria-disabled={remove.isPending}
                  onClick={() => remove.mutate(one)}
                >
                  <XIcon />
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </Sheet>
  );
}

const putException = ({
  tool_name,
  user,
  permission,
  reason,
}: Pick<PolicyException, "tool_name" | "permission" | "reason"> & { user: { id: string } }) =>
  unwrap(
    api.PUT("/api/v1/admin/tools/{tool_name}/people/{user_id}", {
      params: { path: { tool_name, user_id: user.id } },
      body: { permission, reason },
    }),
  );

function NewException({ tools, onDone }: { tools: Tool[]; onDone: () => void }) {
  const t = useT();
  const [person, setPerson] = useState<{ id: string; name: string } | null>(null);
  const [tool, setTool] = useState("");
  const [permission, setPermission] = useState<Permission>("auto");
  const [reason, setReason] = useState("");
  const save = useSaving(putException, AFFECTED, { meta: { quiet: true }, onSuccess: onDone });
  const canSave = person !== null && tool !== "" && !save.isPending;
  return (
    <DialogContent title={t("New exception")}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (canSave) save.mutate({ tool_name: tool, user: person, permission, reason: reason.trim() });
        }}
      >
        <DialogBody className="grid gap-4 sm:grid-cols-2">
          <Field label={t("For whom")} className="col-span-full">
            {(control) => (
              <PersonPicker value={person} onChange={setPerson} none={t("Choose a colleague")} {...control} />
            )}
          </Field>
          <Field label={t("Action")}>
            {(control) => (
              <Select
                value={tool}
                onChange={setTool}
                placeholder={t("Please choose")}
                options={tools.map(({ name, title }) => ({ value: name, label: title }))}
                {...control}
              />
            )}
          </Field>
          <Field label={t("The assistant")}>
            {(control) => (
              <Select
                value={permission}
                onChange={(next) => setPermission(next as Permission)}
                options={choicesIn(t)}
                {...control}
              />
            )}
          </Field>
          <Field
            label={t("Why")}
            hint={t("So that somebody still understands it in a year.")}
            className="col-span-full"
          >
            {(control) => (
              <Input
                maxLength={300}
                value={reason}
                onChange={(event) => setReason(event.target.value)}
                {...control}
              />
            )}
          </Field>
          <FormError error={save.error} className="col-span-full" />
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={!canSave}>
            {t("Save")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
