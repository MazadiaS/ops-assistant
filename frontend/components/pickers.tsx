"use client";

import Link from "next/link";
import { useState } from "react";

import { useT } from "@/components/language";
import { Combobox } from "@/components/ui/combobox";
import { Select } from "@/components/ui/select";
import { useSettled } from "@/lib/hooks";
import { useClients, useColleagues, useTeams } from "@/lib/queries";
import { useSession } from "@/lib/session";

type Named = { id: string; name: string };
type ControlProps = {
  id?: string;
  disabled?: boolean;
  className?: string;
  "aria-label"?: string;
  "aria-invalid"?: true;
  "aria-describedby"?: string;
};

export function ClientPicker({
  value,
  onChange,
  none,
  ...control
}: ControlProps & { value: Named | null; onChange: (client: Named | null) => void; none?: string }) {
  const t = useT();
  const [search, setSearch] = useState("");
  const q = useSettled(search);
  const clients = useClients({ q, limit: 30 });
  return (
    <Combobox
      value={value?.id ?? null}
      label={value?.name ?? null}
      onChange={(option) => onChange(option && { id: option.value, name: option.label })}
      options={(clients.data?.items ?? []).map(({ id, name, team }) => ({
        value: id,
        label: name,
        detail: team.name,
      }))}
      onSearch={setSearch}
      isLoading={clients.isFetching}
      none={none ?? t("No client")}
      placeholder={t("Search a client")}
      {...control}
    />
  );
}

export function PersonPicker({
  value,
  onChange,
  none,
  ...control
}: ControlProps & { value: Named | null; onChange: (person: Named | null) => void; none?: string }) {
  const t = useT();
  const { me } = useSession();
  const [search, setSearch] = useState("");
  const words = search.toLocaleLowerCase().split(/\s+/).filter(Boolean);
  const people = (useColleagues().data ?? [])
    .filter(({ full_name, job_title }) => {
      const text = `${full_name} ${job_title}`.toLocaleLowerCase();
      return words.every((word) => text.includes(word));
    })
    // Most people look for themselves.
    .sort((a, b) => Number(b.id === me.user.id) - Number(a.id === me.user.id));
  return (
    <Combobox
      value={value?.id ?? null}
      label={value?.name ?? null}
      onChange={(option) => onChange(option && { id: option.value, name: option.label })}
      options={people.map(({ id, full_name, job_title }) => ({
        value: id,
        label: full_name,
        detail: id === me.user.id ? t("you") : job_title,
      }))}
      onSearch={setSearch}
      none={none ?? t("Nobody")}
      placeholder={t("Search a colleague")}
      {...control}
    />
  );
}

const NONE = "none";

export function TeamSelect({
  value,
  onChange,
  none,
  isMineOnly,
  ...control
}: Omit<ControlProps, "className"> & {
  value: string | null;
  onChange: (id: string | null) => void;
  /** What it says for no team. Without it, a team has to be chosen. */
  none?: string;
  isMineOnly?: boolean;
}) {
  const t = useT();
  const { me, isAtLeast } = useSession();
  const { data: all = [], isSuccess } = useTeams();
  const mine = new Set(me.teams.map(({ id }) => id));
  const teams = isMineOnly && !me.user.all_teams ? all.filter(({ id }) => mine.has(id)) : all;
  if (isSuccess && !none && teams.length === 0) {
    return (
      <p id={control.id} className="text-sm text-muted-foreground">
        {all.length > 0
          ? t("You are not in a team yet. An administrator can add you to one.")
          : isAtLeast("admin")
            ? t.rich("There is no team yet. <link>Create one first</link>", {
                link: (words) => (
                  <Link
                    href="/admin/people"
                    className="rounded-xs font-semibold text-primary underline-offset-3 hover:underline"
                  >
                    {words}
                  </Link>
                ),
              })
            : t("There is no team yet. An administrator can create one.")}
      </p>
    );
  }
  return (
    <Select
      value={value ?? (none ? NONE : "")}
      onChange={(id) => onChange(id === NONE ? null : id)}
      placeholder={t("Choose a team")}
      options={[
        ...(none ? [{ value: NONE, label: none }] : []),
        ...teams.map(({ id, name }) => ({ value: id, label: name })),
      ]}
      {...control}
    />
  );
}
