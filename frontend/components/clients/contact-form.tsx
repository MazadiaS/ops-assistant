"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useState } from "react";
import { Controller, useForm } from "react-hook-form";

import { Answers } from "@/components/answers";
import { useT } from "@/components/language";
import { FormError } from "@/components/page";
import { Button } from "@/components/ui/button";
import { DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field, Toggle } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { api, unwrap } from "@/lib/api-client";
import { useSaving } from "@/lib/queries";
import { emailAddress, optional, required, z } from "@/lib/validation";
import type { Contact } from "@/types";

const schema = z.object({
  name: required("Please enter a name.", 120),
  title: optional(120),
  phone: optional(40),
  email: z.union([z.literal(""), emailAddress]),
  isPrimary: z.boolean(),
});

export function ContactForm({
  clientId,
  contact,
  onDone,
}: {
  clientId: string;
  contact: Contact | null;
  onDone: () => void;
}) {
  const t = useT();
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: {
      name: contact?.name ?? "",
      title: contact?.title ?? "",
      phone: contact?.phone ?? "",
      email: contact?.email ?? "",
      isPrimary: contact?.is_primary ?? false,
    },
  });
  const path = { client_id: clientId };
  const save = useSaving(
    (values: z.output<typeof schema>) => {
      const body = {
        name: values.name,
        title: values.title,
        phone: values.phone || null,
        email: values.email || null,
        is_primary: values.isPrimary,
      };
      return unwrap(
        contact
          ? api.PUT("/api/v1/clients/{client_id}/contacts/{contact_id}", {
              params: { path: { ...path, contact_id: contact.id } },
              body,
            })
          : api.POST("/api/v1/clients/{client_id}/contacts", { params: { path }, body }),
      );
    },
    ["client", "activity"],
    { meta: { quiet: true }, onSuccess: onDone },
  );
  const [isRemoving, setRemoving] = useState(false);
  const remove = useSaving(
    (id: string) =>
      unwrap(
        api.DELETE("/api/v1/clients/{client_id}/contacts/{contact_id}", {
          params: { path: { ...path, contact_id: id } },
        }),
      ),
    ["client", "activity"],
    { meta: { quiet: true }, onSuccess: onDone },
  );
  const { errors, isDirty } = form.formState;

  // Both are the same dialog, so that the way back to the page stays the same.
  if (contact && isRemoving)
    return (
      <DialogContent
        title={t("Remove {name}?", { name: contact.name })}
        description={t("The name, the phone number and the email address disappear for good.")}
      >
        <Answers
          yes={t("Remove")}
          onYes={() => remove.mutate(contact.id)}
          isBusy={remove.isPending}
          onKeep={() => setRemoving(false)}
          error={remove.error}
        />
      </DialogContent>
    );
  return (
    <DialogContent
      title={contact ? t("Edit the contact") : t("New contact")}
      onPointerDownOutside={(event) => isDirty && event.preventDefault()}
    >
      <form noValidate onSubmit={form.handleSubmit((values) => !save.isPending && save.mutate(values))}>
        <DialogBody className="grid gap-4 sm:grid-cols-2">
          <Field label={t("person::Name")} error={errors.name?.message}>
            {(control) => <Input autoFocus {...control} {...form.register("name")} />}
          </Field>
          <Field label={t("What they do")} error={errors.title?.message}>
            {(control) => (
              <Input placeholder={t("Office Manager")} {...control} {...form.register("title")} />
            )}
          </Field>
          <Field label={t("Phone")} error={errors.phone?.message}>
            {(control) => <Input type="tel" {...control} {...form.register("phone")} />}
          </Field>
          <Field label={t("Email")} error={errors.email?.message}>
            {(control) => <Input type="email" {...control} {...form.register("email")} />}
          </Field>
          <Controller
            name="isPrimary"
            control={form.control}
            render={({ field }) => (
              <div className="col-span-full">
                <Toggle
                  label={t("Main contact")}
                  hint={t("The assistant names this person when somebody asks whom to call.")}
                  checked={field.value}
                  onChange={field.onChange}
                />
              </div>
            )}
          />
          <FormError error={save.error} className="col-span-full" />
        </DialogBody>
        <DialogFooter>
          {contact && (
            <Button
              variant="ghost"
              onClick={() => setRemoving(true)}
              className="mr-auto -ml-2 text-destructive"
            >
              {t("Remove…")}
            </Button>
          )}
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={save.isPending}>
            {save.isPending ? t("Saving…") : t("Save")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}
