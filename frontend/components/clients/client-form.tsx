"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";

import { useT } from "@/components/language";
import { FormError, Overtaken } from "@/components/page";
import { PersonPicker, TeamSelect } from "@/components/pickers";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { Select } from "@/components/ui/select";
import { api, unwrap } from "@/lib/api-client";
import { changed, isOvertaken } from "@/lib/changes";
import { CLIENT_STATUS, options } from "@/lib/labels";
import { useSaving } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { Plain } from "@/lib/speak";
import { optional, required, says, website, z } from "@/lib/validation";
import type { Client, ClientStatus } from "@/types";

type Named = { id: string; name: string };

const optionalNumber = (message: Plain, whole: boolean) =>
  z
    .string()
    .trim()
    .refine(
      (text) => text === "" || (whole ? /^\d{1,4}$/ : /^\d{1,9}([.,]\d{1,2})?$/).test(text),
      says(message),
    );

const schema = z.object({
  name: required("Please enter the name.", 160),
  aliases: optional(1000),
  team: z.string(says("Please choose a team.")).min(1, says("Please choose a team.")),
  status: z.custom<ClientStatus>(),
  industry: optional(120),
  location: optional(160),
  website,
  plan: optional(120),
  hours: optionalNumber("Please enter whole hours, such as 4.", true),
  about: optional(5000),
  manager: z.custom<Named | null>(),
  value: optionalNumber("Please enter an amount, such as 2400.", false),
  renews: z.string(),
});

type Values = z.output<typeof schema>;

const bodyOf = (values: Values) => ({
  name: values.name,
  aliases: values.aliases
    .split(",")
    .map((alias) => alias.trim())
    .filter(Boolean),
  team_id: values.team,
  status: values.status,
  industry: values.industry,
  location: values.location,
  website: values.website || null,
  plan: values.plan,
  response_hours: values.hours ? Number(values.hours) : null,
  about: values.about,
  account_manager_id: values.manager?.id ?? null,
  monthly_value_cents: values.value ? Math.round(Number(values.value.replace(",", ".")) * 100) : null,
  renews_on: values.renews || null,
});

function valuesOf(client: Client | undefined, teams: { id: string }[]): Values {
  const cents = client?.contract?.monthly_value_cents;
  return {
    name: client?.name ?? "",
    aliases: client?.aliases.join(", ") ?? "",
    // Whoever has only one team need not choose it.
    team: client?.team.id ?? (teams.length === 1 ? teams[0]!.id : ""),
    status: client?.status ?? "onboarding",
    industry: client?.industry ?? "",
    location: client?.location ?? "",
    website: client?.website ?? "",
    plan: client?.plan ?? "",
    hours: client?.response_hours?.toString() ?? "",
    about: client?.about ?? "",
    manager: client?.account_manager
      ? { id: client.account_manager.id, name: client.account_manager.full_name }
      : null,
    value: cents ? String(cents / 100) : "",
    renews: client?.contract?.renews_on ?? "",
  };
}

/** The content of a dialog, for a new client or an existing one. */
export function ClientForm({ client, onDone }: { client?: Client; onDone: (client: Client) => void }) {
  const t = useT();
  const { teams } = useSession().me;
  // As it was when this was opened. Colleagues may change something meanwhile.
  const [before] = useState(() => valuesOf(client, teams));
  const form = useForm({ resolver: zodResolver(schema), defaultValues: before });
  const save = useSaving(
    (values: Values) =>
      unwrap(
        client
          ? api.PATCH("/api/v1/clients/{client_id}", {
              params: { path: { client_id: client.id } },
              body: changed(bodyOf(before), bodyOf(values)),
            })
          : api.POST("/api/v1/clients", { body: bodyOf(values) }),
      ),
    ["clients", "client", "tasks", "activity"],
    { meta: { quiet: true }, onSuccess: onDone },
  );
  const { errors, isDirty } = form.formState;
  const isBehind =
    client !== undefined &&
    !save.isPending &&
    isOvertaken(bodyOf(before), bodyOf(valuesOf(client, teams)), bodyOf(form.watch()));

  return (
    <DialogContent
      title={client ? t("Edit {name}", { name: client.name }) : t("New client")}
      placement="side"
      onPointerDownOutside={(event) => isDirty && event.preventDefault()}
    >
      <form
        noValidate
        onSubmit={form.handleSubmit((values) => !save.isPending && save.mutate(values))}
        className="flex min-h-0 flex-1 flex-col"
      >
        <DialogBody className="grid content-start gap-4 sm:grid-cols-2">
          <Field label={t("Name")} error={errors.name?.message} className="col-span-full">
            {(control) => <Input autoFocus={!client} {...control} {...form.register("name")} />}
          </Field>
          <Field
            label={t("Also called")}
            hint={t(
              "Separated by commas. The assistant understands these names too, also when they are spoken.",
            )}
            error={errors.aliases?.message}
            className="col-span-full"
          >
            {(control) => <Input {...control} {...form.register("aliases")} />}
          </Field>
          <Controller
            name="team"
            control={form.control}
            render={({ field }) => (
              <Field label={t("Team")} error={errors.team?.message}>
                {(control) => (
                  <TeamSelect
                    value={field.value}
                    onChange={(id) => field.onChange(id ?? "")}
                    isMineOnly
                    {...control}
                  />
                )}
              </Field>
            )}
          />
          <Controller
            name="status"
            control={form.control}
            render={({ field }) => (
              <Field label={t("Status")}>
                {(control) => (
                  <Select
                    value={field.value}
                    onChange={field.onChange}
                    options={options(t, CLIENT_STATUS)}
                    {...control}
                  />
                )}
              </Field>
            )}
          />
          <Controller
            name="manager"
            control={form.control}
            render={({ field }) => (
              <Field label={t("Account manager")}>
                {(control) => <PersonPicker value={field.value} onChange={field.onChange} {...control} />}
              </Field>
            )}
          />
          <Field label={t("Industry")} error={errors.industry?.message}>
            {(control) => <Input {...control} {...form.register("industry")} />}
          </Field>
          <Field label={t("Location")} error={errors.location?.message}>
            {(control) => <Input {...control} {...form.register("location")} />}
          </Field>
          <Field label={t("Website")} error={errors.website?.message}>
            {(control) => (
              <Input
                // Not "url": some keyboards then offer no way to write anything but an address.
                inputMode="url"
                autoCapitalize="none"
                placeholder="company.com"
                {...control}
                {...form.register("website")}
              />
            )}
          </Field>
          <Field label={t("Plan")} error={errors.plan?.message}>
            {(control) => <Input placeholder="Managed Plus" {...control} {...form.register("plan")} />}
          </Field>
          <Field label={t("Response time in hours")} error={errors.hours?.message}>
            {(control) => <Input inputMode="numeric" {...control} {...form.register("hours")} />}
          </Field>
          <Field label={t("Monthly value in dollars")} error={errors.value?.message}>
            {(control) => <Input inputMode="decimal" {...control} {...form.register("value")} />}
          </Field>
          <Field label={t("Contract renews on")}>
            {(control) => <Input type="date" {...control} {...form.register("renews")} />}
          </Field>
          <Field
            label={t("Good to know")}
            hint={t("What everybody who works for this client should know. The assistant reads it, too.")}
            error={errors.about?.message}
            className="col-span-full"
          >
            {(control) => <Textarea className="min-h-32" {...control} {...form.register("about")} />}
          </Field>
          <div className="col-span-full">{isBehind ? <Overtaken /> : <FormError error={save.error} />}</div>
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={save.isPending}>
            {save.isPending ? t("Saving…") : client ? t("Save") : t("Add client")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
