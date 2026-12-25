"use client";

import { useState } from "react";

import { useT } from "@/components/language";
import { Facts, FormError, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input, Textarea } from "@/components/ui/input";
import { useConnection, useSettings } from "@/lib/admin";
import { api, unwrap } from "@/lib/api-client";
import { notify } from "@/lib/notify";
import { hasFailed, useSaving } from "@/lib/queries";
import type { Plain } from "@/lib/speak";
import type { CompanySettings } from "@/types";

export function Settings() {
  const t = useT();
  const settings = useSettings();
  return (
    <Page wide className="*:max-w-3xl">
      <PageHeader title={t("Settings")} />
      {hasFailed(settings) ? (
        <Problem error={settings.error} retry={() => void settings.refetch()} />
      ) : !settings.data ? (
        <Loading rows={6} />
      ) : (
        <>
          {/* Saved by a colleague meanwhile: then the form begins again with that. */}
          <Company key={`company/${JSON.stringify(settings.data)}`} settings={settings.data} />
          <Limits key={`limits/${JSON.stringify(settings.data)}`} settings={settings.data} />
        </>
      )}
      <Connections />
    </Page>
  );
}

function useSave(message: string) {
  return useSaving(
    (body: Partial<CompanySettings>) => unwrap(api.PATCH("/api/v1/admin/settings", { body })),
    ["settings", "me", "stats", "audit"],
    { meta: { quiet: true }, onSuccess: () => notify.success(message) },
  );
}

function Company({ settings }: { settings: CompanySettings }) {
  const t = useT();
  const [name, setName] = useState(settings.company_name);
  const [about, setAbout] = useState(settings.company_about);
  const save = useSave(t("Saved."));
  const isDirty = name.trim() !== settings.company_name || about.trim() !== settings.company_about;
  return (
    <Sheet>
      <SheetHeader title={t("Company")} className="border-b" />
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (isDirty && name.trim() && !save.isPending)
            save.mutate({ company_name: name.trim(), company_about: about.trim() });
        }}
        className="grid gap-4 p-4"
      >
        <Field label={t("Name")}>
          {(control) => (
            <Input
              maxLength={120}
              value={name}
              onChange={(event) => setName(event.target.value)}
              className="sm:max-w-96"
              {...control}
            />
          )}
        </Field>
        <Field
          label={t("What the assistant should know about it")}
          hint={t(
            "What the company does, where it works, words that only you use. It is part of every conversation.",
          )}
        >
          {(control) => (
            <Textarea
              maxLength={1000}
              value={about}
              onChange={(event) => setAbout(event.target.value)}
              {...control}
            />
          )}
        </Field>
        <FormError error={save.error} />
        <Button
          type="submit"
          aria-disabled={!isDirty || !name.trim() || save.isPending}
          className="justify-self-start"
        >
          {t("Save")}
        </Button>
      </form>
    </Sheet>
  );
}

const textOf = (value: number | null) => (value === null ? "" : String(value));
/** Empty means: no limit. Something that is not a number is undefined. */
const numberOf = (text: string): number | null | undefined => {
  const clean = text.trim().replace(",", ".");
  if (!clean) return null;
  return /^\d+(\.\d{1,2})?$/.test(clean) ? Number(clean) : undefined;
};

function Limits({ settings }: { settings: CompanySettings }) {
  const t = useT();
  const [monthly, setMonthly] = useState(textOf(settings.monthly_budget));
  const [daily, setDaily] = useState(textOf(settings.daily_budget_per_person));
  const [days, setDays] = useState(textOf(settings.keep_conversations_days));
  const save = useSave(t("Saved. The new limits count from now on."));
  const amounts = [numberOf(monthly), numberOf(daily)];
  const kept = /^\d{0,4}$/.test(days.trim()) && days.trim() !== "0" ? numberOf(days) : undefined;
  const isValid = !amounts.includes(undefined) && kept !== undefined;
  const isDirty =
    amounts[0] !== settings.monthly_budget ||
    amounts[1] !== settings.daily_budget_per_person ||
    kept !== settings.keep_conversations_days;
  const wrong = (value: number | null | undefined, message: string) =>
    value === undefined ? message : undefined;
  return (
    <Sheet>
      <SheetHeader
        title={t("Limits")}
        description={t("An empty field means that there is no limit.")}
        className="border-b"
      />
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (isDirty && isValid && !save.isPending)
            save.mutate({
              monthly_budget: amounts[0],
              daily_budget_per_person: amounts[1],
              keep_conversations_days: kept,
            });
        }}
        className="grid gap-4 p-4 sm:grid-cols-2"
      >
        <Field
          label={t("Budget for a month, in dollars")}
          hint={t("When it is used up, the assistant pauses until the next month. Everything else goes on.")}
          error={wrong(amounts[0], t("Please enter an amount, such as 150."))}
        >
          {(control) => (
            <Input
              inputMode="decimal"
              value={monthly}
              onChange={(event) => setMonthly(event.target.value)}
              {...control}
            />
          )}
        </Field>
        <Field
          label={t("For each person within 24 hours, in dollars")}
          hint={t("So that nobody uses up everything by accident.")}
          error={wrong(amounts[1], t("Please enter an amount, such as 5."))}
        >
          {(control) => (
            <Input
              inputMode="decimal"
              value={daily}
              onChange={(event) => setDaily(event.target.value)}
              {...control}
            />
          )}
        </Field>
        <Field
          label={t("Delete conversations after so many days")}
          hint={t("Counted from the last message. Tasks, notes and the audit log stay.")}
          error={wrong(kept, t("Please enter whole days, such as 365."))}
        >
          {(control) => (
            <Input
              inputMode="numeric"
              value={days}
              onChange={(event) => setDays(event.target.value)}
              {...control}
            />
          )}
        </Field>
        <FormError error={save.error} className="col-span-full" />
        <Button
          type="submit"
          aria-disabled={!isDirty || !isValid || save.isPending}
          className="col-start-1 justify-self-start"
        >
          {t("Save")}
        </Button>
      </form>
    </Sheet>
  );
}

const COMPANIES: Record<string, string> = {
  anthropic: "Anthropic",
  openai: "OpenAI",
  deepseek: "DeepSeek",
  elevenlabs: "ElevenLabs",
};
const PLACES: Record<string, Plain> = {
  "self-hosted": "service::On your own server",
  local: "service::On your own server",
  browser: "service::In the browser of each person",
  demo: "service::None: fixed answers for a demonstration",
};

function Connections() {
  const t = useT();
  const connection = useConnection();
  if (!connection.data) return null;
  const { provider, default_model, stt, tts } = connection.data;
  const nameOf = (service: string) =>
    service in PLACES ? t(PLACES[service]!) : (COMPANIES[service] ?? service);
  return (
    <Sheet>
      <SheetHeader
        title={t("Connected services")}
        description={t("These are set on the server, together with their keys. Nobody can read a key here.")}
        className="border-b"
      />
      <Facts
        className="p-4 sm:grid-cols-3"
        items={[
          [
            t("model::Thinks and writes"),
            provider
              ? [nameOf(provider), provider !== "demo" && default_model].filter(Boolean).join(", ")
              : t("service::Nothing yet"),
          ],
          [t("model::Listens"), nameOf(stt)],
          [t("model::Speaks"), nameOf(tts)],
        ]}
      />
    </Sheet>
  );
}
