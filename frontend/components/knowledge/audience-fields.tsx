"use client";

import { useT } from "@/components/language";
import { ClientPicker, TeamSelect } from "@/components/pickers";
import { Field } from "@/components/ui/field";
import { Select } from "@/components/ui/select";
import { DOCUMENT_KIND, FROM_ROLE, options } from "@/lib/labels";
import { useSession } from "@/lib/session";
import type { DocumentKind, Role } from "@/types";

export type Audience = {
  kind: DocumentKind;
  team: string | null;
  client: { id: string; name: string } | null;
  role: Role;
};

/** What kind of document it is, and who may read it. */
export function AudienceFields({
  value,
  onChange,
}: {
  value: Audience;
  onChange: (value: Audience) => void;
}) {
  const t = useT();
  const { isAtLeast } = useSession();
  const set = (change: Partial<Audience>) => onChange({ ...value, ...change });
  return (
    <div className="grid gap-4 sm:grid-cols-2">
      <Field label={t("Kind")}>
        {(control) => (
          <Select
            value={value.kind}
            onChange={(kind) => set({ kind: kind as DocumentKind })}
            options={options(t, DOCUMENT_KIND)}
            {...control}
          />
        )}
      </Field>
      <Field label={t("document::About")}>
        {(control) => (
          <ClientPicker
            none={t("No client in particular")}
            value={value.client}
            // The team that looks after the client reads it. A second team would only narrow it down.
            onChange={(client) => set({ client, team: client ? null : value.team })}
            {...control}
          />
        )}
      </Field>
      <Field label={t("Who can read it")}>
        {(control) => (
          <Select
            value={value.role}
            onChange={(role) => set({ role: role as Role })}
            options={options(t, FROM_ROLE).filter(
              ({ value: role }) => role !== "admin" || isAtLeast("admin"),
            )}
            {...control}
          />
        )}
      </Field>
      {!value.client && (
        <Field label={t("In which team")}>
          {(control) => (
            <TeamSelect
              value={value.team}
              onChange={(team) => set({ team })}
              none={t("All teams")}
              isMineOnly
              {...control}
            />
          )}
        </Field>
      )}
      <p className="col-span-full text-sm text-muted-foreground">
        {value.client && t("Only people who can see {name} can read it.", { name: value.client.name })}{" "}
        {t("The assistant uses a document only when it answers somebody who can read it.")}
      </p>
    </div>
  );
}
