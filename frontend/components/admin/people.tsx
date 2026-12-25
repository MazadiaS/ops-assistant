"use client";

import {
  CopyIcon,
  KeyRoundIcon,
  LogOutIcon,
  PencilIcon,
  PlusIcon,
  Trash2Icon,
  UserPlusIcon,
} from "lucide-react";
import { useState } from "react";

import { Answers } from "@/components/answers";
import { useT } from "@/components/language";
import { Empty, FormError, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { Avatar } from "@/components/person";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Toggle } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useInvitations, usePeople } from "@/lib/admin";
import { api, unwrap } from "@/lib/api-client";
import { copyText } from "@/lib/clipboard";
import { options, ROLE } from "@/lib/labels";
import { notify } from "@/lib/notify";
import { hasFailed, useSaving, useTeams } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { Plain } from "@/lib/speak";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import { emailAddress } from "@/lib/validation";
import type { Invitation, Role, Team, User } from "@/types";

const ROLES: Record<Role, Plain> = {
  support: "Support: works on tasks",
  manager: "Manager: also manages clients and documents",
  admin: "Admin: everything, and this area",
};

type Open =
  { what: "person"; person: User } | { what: "invite" } | { what: "team"; team: Team | null } | null;

export function People() {
  const t = useT();
  const people = usePeople();
  const time = useTime();
  const { me } = useSession();
  const [open, setOpen] = useState<Open>(null);
  const close = () => setOpen(null);
  return (
    <Page wide>
      <PageHeader
        title={t("People")}
        description={t(
          "Who can sign in, what they may do, and which teams they belong to. Everybody sees the clients and tasks of their own teams.",
        )}
        actions={
          <Button onClick={() => setOpen({ what: "invite" })}>
            <UserPlusIcon /> {t("Invite")}
          </Button>
        }
      />
      <Dialog open={open !== null} onOpenChange={(next) => !next && close()}>
        {open?.what === "person" && <EditPerson person={open.person} onDone={close} />}
        {open?.what === "invite" && <Invite />}
        {open?.what === "team" && <EditTeam team={open.team} onDone={close} />}
      </Dialog>
      <Sheet>
        {hasFailed(people) ? (
          <Problem error={people.error} retry={() => void people.refetch()} />
        ) : !people.data ? (
          <Loading rows={8} />
        ) : (
          <Table>
            <thead className="max-md:sr-only">
              <tr className="border-b">
                <Head>{t("person::Name")}</Head>
                <Head>{t("Role")}</Head>
                <Head>{t("Teams")}</Head>
                <Head>{t("Last signed in")}</Head>
                <Head>
                  <span className="sr-only">{t("Edit")}</span>
                </Head>
              </tr>
            </thead>
            <tbody>
              {people.data.map((person) => (
                <Row
                  key={person.id}
                  className={cn(
                    "relative hover:bg-secondary/60 max-md:grid max-md:grid-cols-[1fr_auto] max-md:items-center max-md:gap-x-2 max-md:px-4 max-md:py-2.5",
                    !person.is_active && "text-muted-foreground",
                  )}
                >
                  <Cell className="max-md:p-0 max-md:first:pl-0">
                    <span className="flex items-center gap-3">
                      <Avatar name={person.full_name} className="size-7" />
                      <span className="grid min-w-0">
                        <span className="font-semibold max-md:wrap-anywhere md:truncate">
                          {person.full_name}
                          {person.id === me.user.id && (
                            <span className="font-normal text-muted-foreground"> {t("(you)")}</span>
                          )}
                          {!person.is_active && <span className="font-normal"> {t("(cannot sign in)")}</span>}
                        </span>
                        <span className="text-xs text-muted-foreground max-md:wrap-anywhere md:truncate">
                          {person.email}
                          <span className="md:hidden"> · {t(ROLE[person.role])}</span>
                        </span>
                      </span>
                    </span>
                  </Cell>
                  <Cell className="whitespace-nowrap max-md:hidden">{t(ROLE[person.role])}</Cell>
                  <Cell className="max-w-72 max-md:hidden">
                    {person.all_teams || person.role === "admin"
                      ? t("All teams")
                      : person.teams.map(({ name }) => name).join(", ") || t("teams::None")}
                  </Cell>
                  <Cell className="whitespace-nowrap text-muted-foreground max-md:hidden">
                    {person.last_login_at ? time.ago(person.last_login_at) : t("never")}
                  </Cell>
                  <Cell className="w-0 text-right max-md:w-auto max-md:p-0 max-md:last:pr-0">
                    <Button
                      variant="ghost"
                      size="icon-sm"
                      aria-label={t("Edit {name}", { name: person.full_name })}
                      onClick={() => setOpen({ what: "person", person })}
                      className="after:absolute after:inset-0"
                    >
                      <PencilIcon />
                    </Button>
                  </Cell>
                </Row>
              ))}
            </tbody>
          </Table>
        )}
      </Sheet>
      <Invitations />
      <Teams onEdit={(team) => setOpen({ what: "team", team })} />
    </Page>
  );
}

/** The role and the teams, for a new person and for one who is already here. */
type Access = { role: Role; allTeams: boolean; teams: string[] };

function AccessFields({ value, onChange }: { value: Access; onChange: (value: Access) => void }) {
  const t = useT();
  const teams = useTeams().data ?? [];
  const set = (change: Partial<Access>) => onChange({ ...value, ...change });
  return (
    <>
      <Field label={t("Role")}>
        {(control) => (
          <Select
            value={value.role}
            onChange={(role) => set({ role: role as Role })}
            options={options(t, ROLES)}
            {...control}
          />
        )}
      </Field>
      <fieldset className="grid gap-3">
        <legend className="mb-2 text-sm font-semibold">{t("Teams")}</legend>
        {value.role === "admin" ? (
          <p className="text-sm text-muted-foreground">
            {t("Administrators see all teams. Here you can say which ones they belong to.")}
          </p>
        ) : (
          <Toggle
            label={t("All teams")}
            hint={t("Also the ones that are added later.")}
            checked={value.allTeams}
            onChange={(allTeams) => set({ allTeams })}
          />
        )}
        {(!value.allTeams || value.role === "admin") &&
          teams.map(({ id, name }) => (
            <Toggle
              key={id}
              label={name}
              checked={value.teams.includes(id)}
              onChange={(isIn) =>
                set({ teams: isIn ? [...value.teams, id] : value.teams.filter((one) => one !== id) })
              }
            />
          ))}
      </fieldset>
    </>
  );
}

/** A link that somebody has to send by hand. It is shown only once. */
function LinkToSend({ link, children }: { link: string; children: string }) {
  const t = useT();
  return (
    <div className="grid gap-2">
      <p className="text-sm">{children}</p>
      <div className="flex gap-2">
        <Input readOnly value={link} aria-label={t("Link")} onFocus={(event) => event.target.select()} />
        <Button variant="outline" onClick={() => void copyText(link, t("The link is copied."))}>
          <CopyIcon /> {t("Copy")}
        </Button>
      </div>
    </div>
  );
}

function EditPerson({ person, onDone }: { person: User; onDone: () => void }) {
  const t = useT();
  const time = useTime();
  const { me } = useSession();
  const isMe = person.id === me.user.id;
  const path = { user_id: person.id };
  const [name, setName] = useState(person.full_name);
  const [title, setTitle] = useState(person.job_title);
  const [isActive, setActive] = useState(person.is_active);
  const [access, setAccess] = useState<Access>({
    role: person.role,
    allTeams: person.all_teams,
    teams: person.teams.map(({ id }) => id),
  });
  const save = useSaving(
    () =>
      unwrap(
        api.PATCH("/api/v1/admin/people/{user_id}", {
          params: { path },
          body: {
            full_name: name.trim(),
            job_title: title.trim(),
            role: access.role,
            all_teams: access.allTeams,
            team_ids: access.teams,
            is_active: isActive,
          },
        }),
      ),
    ["people", "colleagues", "teams", "audit"],
    { meta: { quiet: true }, onSuccess: onDone },
  );
  const reset = useSaving(
    () => unwrap(api.POST("/api/v1/admin/people/{user_id}/password-reset", { params: { path } })),
    ["audit"],
  );
  const signOut = useSaving(
    () => unwrap(api.POST("/api/v1/admin/people/{user_id}/sign-out", { params: { path } })),
    ["audit"],
    {
      onSuccess: () => notify.success(t("{name} is signed out everywhere.", { name: person.full_name })),
    },
  );
  return (
    <DialogContent title={person.full_name} description={person.email} placement="side">
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (name.trim() && !save.isPending) save.mutate(undefined);
        }}
        className="flex min-h-0 flex-1 flex-col"
      >
        <DialogBody className="grid content-start gap-5">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label={t("person::Name")}>
              {(control) => (
                <Input
                  maxLength={120}
                  value={name}
                  onChange={(event) => setName(event.target.value)}
                  {...control}
                />
              )}
            </Field>
            <Field label={t("Job title")}>
              {(control) => (
                <Input
                  maxLength={120}
                  value={title}
                  onChange={(event) => setTitle(event.target.value)}
                  {...control}
                />
              )}
            </Field>
          </div>
          <AccessFields value={access} onChange={setAccess} />
          <Toggle
            label={t("Can sign in")}
            hint={
              isMe
                ? t("You cannot take away your own access. Another administrator can.")
                : t("Without it, everything this person did stays, but they are signed out at once.")
            }
            checked={isActive}
            onChange={setActive}
            disabled={isMe}
          />
          <FormError error={save.error} />
          {person.is_active && (
            <div className="grid gap-3 border-t pt-4">
              <h3 className="text-sm">{t("Signing in")}</h3>
              {reset.data ? (
                <LinkToSend link={reset.data.link}>
                  {t("Send this link to {name}. It works once, until {time}.", {
                    name: person.full_name,
                    time: time.full(reset.data.expires_at),
                  })}
                </LinkToSend>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="outline"
                    size="sm"
                    aria-disabled={reset.isPending}
                    onClick={() => reset.mutate(undefined)}
                  >
                    <KeyRoundIcon /> {t("Link for a new password")}
                  </Button>
                  {!isMe && (
                    <Button
                      variant="outline"
                      size="sm"
                      aria-disabled={signOut.isPending}
                      onClick={() => signOut.mutate(undefined)}
                    >
                      <LogOutIcon /> {t("Sign out everywhere")}
                    </Button>
                  )}
                </div>
              )}
            </div>
          )}
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={!name.trim() || save.isPending}>
            {save.isPending ? t("Saving…") : t("Save")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

function Invite() {
  const t = useT();
  const time = useTime();
  const [email, setEmail] = useState("");
  const [access, setAccess] = useState<Access>({ role: "support", allTeams: false, teams: [] });
  const invite = useSaving(
    () =>
      unwrap(
        api.POST("/api/v1/admin/invitations", {
          body: {
            email: email.trim(),
            role: access.role,
            all_teams: access.allTeams,
            team_ids: access.teams,
          },
        }),
      ),
    ["invitations", "audit"],
    { meta: { quiet: true } },
  );
  const [problem, setProblem] = useState<string>();
  const send = () => {
    if (invite.isPending) return;
    const address = emailAddress.safeParse(email);
    setProblem(address.error?.issues[0]?.message);
    if (address.success) invite.mutate(undefined);
  };
  if (invite.data)
    return (
      <DialogContent title={t("The invitation is ready")}>
        <DialogBody>
          <LinkToSend link={invite.data.link}>
            {t("Send this link to {name}. It works once, until {time}.", {
              name: invite.data.email,
              time: time.full(invite.data.expires_at),
            })}
          </LinkToSend>
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button>{t("button::Done")}</Button>
          </DialogClose>
        </DialogFooter>
      </DialogContent>
    );
  return (
    <DialogContent
      title={t("Invite somebody")}
      description={t("You get a link, and send it to them yourself.")}
    >
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          send();
        }}
        className="flex min-h-0 flex-col"
      >
        <DialogBody className="grid gap-5">
          <Field label={t("Email")} error={problem}>
            {(control) => (
              <Input
                autoFocus
                type="email"
                autoComplete="off"
                maxLength={254}
                value={email}
                onChange={(event) => {
                  setEmail(event.target.value);
                  setProblem(undefined);
                }}
                {...control}
              />
            )}
          </Field>
          <AccessFields value={access} onChange={setAccess} />
          <FormError error={invite.error} />
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={invite.isPending}>
            {invite.isPending ? t("Creating…") : t("Create the link")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

function Invitations() {
  const t = useT();
  const time = useTime();
  const invitations = useInvitations().data ?? [];
  const withdraw = useSaving(
    ({ id }: Invitation) =>
      unwrap(
        api.DELETE("/api/v1/admin/invitations/{invitation_id}", { params: { path: { invitation_id: id } } }),
      ),
    ["invitations", "audit"],
  );
  if (!invitations.length) return null;
  return (
    <Sheet>
      <SheetHeader title={t("Invited, but not here yet")} className="border-b" />
      <ul>
        {invitations.map((one) => (
          <li key={one.id} className="flex items-center gap-3 border-b px-4 py-2.5 text-sm last:border-b-0">
            <div className="grid min-w-0 flex-1">
              <span className="truncate font-semibold">{one.email}</span>
              <span className="text-xs text-muted-foreground">
                {[
                  t(ROLE[one.role]),
                  one.invited_by && t("invited by {name}", { name: one.invited_by.full_name }),
                  t("the link works until {time}", { time: time.full(one.expires_at) }),
                ]
                  .filter(Boolean)
                  .join(", ")}
              </span>
            </div>
            <Button
              variant="outline"
              size="sm"
              aria-disabled={withdraw.isPending}
              onClick={() => withdraw.mutate(one)}
            >
              {t("Withdraw")}
            </Button>
          </li>
        ))}
      </ul>
    </Sheet>
  );
}

function Teams({ onEdit }: { onEdit: (team: Team | null) => void }) {
  const t = useT();
  const teams = useTeams();
  return (
    <Sheet>
      <SheetHeader
        title={t("Teams")}
        actions={
          <Button variant="outline" size="sm" onClick={() => onEdit(null)}>
            <PlusIcon /> {t("New team")}
          </Button>
        }
        className="border-b"
      />
      {!teams.data ? (
        <Loading rows={3} />
      ) : teams.data.length === 0 ? (
        <Empty title={t("No teams yet")} className="py-8">
          {t("Clients and tasks belong to a team, so begin with one.")}
        </Empty>
      ) : (
        <ul>
          {teams.data.map((team) => (
            <li
              key={team.id}
              className="relative flex items-center gap-3 border-b px-4 py-2.5 text-sm last:border-b-0 hover:bg-secondary/60"
            >
              <div className="grid min-w-0 flex-1">
                <span className="font-semibold">{team.name}</span>
                <span className="text-muted-foreground">{team.description}</span>
              </div>
              <span className="text-right text-xs text-muted-foreground">
                {t("{count} person | {count} people", { count: team.member_count })}
                <span className="block">
                  {t("{count} client | {count} clients", { count: team.client_count })}
                </span>
              </span>
              <Button
                variant="ghost"
                size="icon-sm"
                aria-label={t("Edit {name}", { name: team.name })}
                onClick={() => onEdit(team)}
                className="after:absolute after:inset-0"
              >
                <PencilIcon />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </Sheet>
  );
}

function EditTeam({ team, onDone }: { team: Team | null; onDone: () => void }) {
  const t = useT();
  const [name, setName] = useState(team?.name ?? "");
  const [description, setDescription] = useState(team?.description ?? "");
  const affected = ["teams", "people", "colleagues", "me", "audit"];
  const save = useSaving(
    () => {
      const body = { name: name.trim(), description: description.trim() };
      return unwrap(
        team
          ? api.PUT("/api/v1/admin/teams/{team_id}", { params: { path: { team_id: team.id } }, body })
          : api.POST("/api/v1/admin/teams", { body }),
      );
    },
    affected,
    { meta: { quiet: true }, onSuccess: onDone },
  );
  const remove = useSaving(
    (id: string) =>
      unwrap(api.DELETE("/api/v1/admin/teams/{team_id}", { params: { path: { team_id: id } } })),
    affected,
    { meta: { quiet: true }, onSuccess: onDone },
  );
  const [isRemoving, setRemoving] = useState(false);
  const canSave = name.trim() !== "" && !save.isPending;
  // Both are the same dialog, so that the way back to the page stays the same.
  if (team && isRemoving)
    return (
      <DialogContent
        title={t("Delete the team “{name}”?", { name: team.name })}
        description={
          team.member_count > 0
            ? t(
                "{count} person will no longer belong to it. It has to be without clients, tasks and documents. | {count} people will no longer belong to it. It has to be without clients, tasks and documents.",
                { count: team.member_count },
              )
            : t("It has to be without clients, tasks and documents.")
        }
      >
        <Answers
          yes={t("Delete")}
          onYes={() => remove.mutate(team.id)}
          isBusy={remove.isPending}
          onKeep={() => setRemoving(false)}
          error={remove.error}
        />
      </DialogContent>
    );
  return (
    <DialogContent title={team ? t("Edit the team") : t("New team")}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (canSave) save.mutate(undefined);
        }}
      >
        <DialogBody className="grid gap-4">
          <Field label={t("Name")}>
            {(control) => (
              <Input
                autoFocus
                maxLength={80}
                value={name}
                onChange={(event) => setName(event.target.value)}
                {...control}
              />
            )}
          </Field>
          <Field label={t("What it does")}>
            {(control) => (
              <Input
                maxLength={300}
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                {...control}
              />
            )}
          </Field>
          <FormError error={save.error} />
        </DialogBody>
        <DialogFooter>
          {team && (
            <Button
              variant="ghost"
              onClick={() => setRemoving(true)}
              className="mr-auto -ml-2 text-destructive"
            >
              <Trash2Icon /> {t("Delete…")}
            </Button>
          )}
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
