"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useTheme } from "next-themes";
import { useMemo } from "react";
import { useForm } from "react-hook-form";

import { useLanguage, useT } from "@/components/language";
import { LANGUAGE_OPTIONS } from "@/components/language-choice";
import { FormError, Page, PageHeader, Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field, Toggle } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Segments } from "@/components/ui/segments";
import { Select } from "@/components/ui/select";
import { ModeChoice, ModeHint } from "@/components/voice-controls";
import { useVoice } from "@/components/voice/voice-provider";
import { api, unwrap } from "@/lib/api-client";
import { options, ROLE, THEME } from "@/lib/labels";
import { notify } from "@/lib/notify";
import { useSaving } from "@/lib/queries";
import { useKeepInSession, useSession } from "@/lib/session";
import { newPassword, optional, PASSWORD_HINT, required, says, z } from "@/lib/validation";
import type { Preferences } from "@/types";

export function AccountPage() {
  const t = useT();
  const { me } = useSession();
  const teams = me.user.all_teams
    ? t("all teams")
    : me.teams.map(({ name }) => name).join(", ") || t("no team yet");
  return (
    <Page className="max-w-3xl">
      <PageHeader
        title={t("Your account")}
        description={`${me.user.email} · ${t(ROLE[me.user.role])}, ${teams}`}
      />
      <Profile />
      <LanguagePreference />
      <VoicePreferences />
      <Notices />
      <Appearance />
      <Password />
    </Page>
  );
}

const profile = z.object({
  full_name: required("Please enter your name.", 120),
  job_title: optional(120),
});

function Profile() {
  const t = useT();
  const { me } = useSession();
  const keep = useKeepInSession();
  const form = useForm({
    resolver: zodResolver(profile),
    defaultValues: { full_name: me.user.full_name, job_title: me.user.job_title },
  });
  const save = useSaving(
    (body: { full_name?: string; job_title?: string; timezone?: string }) =>
      unwrap(api.PATCH("/api/v1/auth/me", { body })),
    ["colleagues"],
    {
      onSuccess: (saved) => {
        keep(saved);
        form.reset({ full_name: saved.user.full_name, job_title: saved.user.job_title });
        notify.success(t("Saved."));
      },
    },
  );
  const { errors, isDirty } = form.formState;
  const zones = useMemo(() => {
    const known = Intl.supportedValuesOf("timeZone");
    // An older name for a time zone is still a time zone.
    return (known.includes(me.user.timezone) ? known : [me.user.timezone, ...known]).map((zone) => ({
      value: zone,
      label: zone.replaceAll("_", " "),
    }));
  }, [me.user.timezone]);
  return (
    <Sheet>
      <SheetHeader title={t("Profile")} className="border-b" />
      <form
        noValidate
        onSubmit={form.handleSubmit((values) => !save.isPending && save.mutate(values))}
        className="grid gap-4 p-4 sm:grid-cols-2"
      >
        <Field label={t("person::Name")} error={errors.full_name?.message}>
          {(control) => <Input autoComplete="name" {...control} {...form.register("full_name")} />}
        </Field>
        <Field label={t("Job title")} error={errors.job_title?.message}>
          {(control) => (
            <Input autoComplete="organization-title" {...control} {...form.register("job_title")} />
          )}
        </Field>
        <Field
          label={t("Time zone")}
          hint={t("For all dates here, and for what the assistant understands by “tomorrow”.")}
          className="col-span-full"
        >
          {(control) => (
            <Select
              value={me.user.timezone}
              onChange={(timezone) => save.mutate({ timezone })}
              options={zones}
              className="sm:max-w-80"
              {...control}
            />
          )}
        </Field>
        <Button type="submit" aria-disabled={!isDirty || save.isPending} className="justify-self-start">
          {t("Save")}
        </Button>
      </form>
    </Sheet>
  );
}

function usePreferences() {
  const { me } = useSession();
  const keep = useKeepInSession();
  const save = useSaving((body: Partial<Preferences>) => unwrap(api.PATCH("/api/v1/auth/me", { body })), [], {
    onSuccess: keep,
  });
  // What was switched just now already counts, also while the server is still being told.
  const pending = save.isPending ? save.variables : {};
  return { preferences: { ...me.preferences, ...pending }, set: save.mutate };
}

function LanguagePreference() {
  const t = useT();
  const { language } = useLanguage();
  const { set } = usePreferences();
  return (
    <Sheet>
      <SheetHeader title={t("Language")} className="border-b" />
      <div className="grid gap-2 p-4">
        <Segments
          label={t("Language")}
          value={language}
          onChange={(language) => set({ language })}
          options={LANGUAGE_OPTIONS}
        />
        <p className="max-w-lg text-sm text-muted-foreground">
          {t(
            "Of everything the application says. What people have written stays as it is, and the assistant answers in the language of your question.",
          )}
        </p>
      </div>
    </Sheet>
  );
}

function VoicePreferences() {
  const t = useT();
  const { preferences, set } = usePreferences();
  const voice = useVoice();
  return (
    <Sheet>
      <SheetHeader title={t("heading::Talking")} className="border-b" />
      <div className="grid gap-4 p-4">
        <div className="grid gap-2">
          <ModeChoice value={preferences.voice_mode} onChange={(voice_mode) => set({ voice_mode })} />
          <ModeHint mode={preferences.voice_mode} />
        </div>
        <Toggle
          label={t("Short tones")}
          hint={t("When the microphone opens and closes. Useful when you do not look at the screen.")}
          checked={preferences.voice_cues}
          onChange={(voice_cues) => {
            voice.setCues(voice_cues);
            set({ voice_cues });
          }}
        />
      </div>
    </Sheet>
  );
}

function Notices() {
  const t = useT();
  const { preferences, set } = usePreferences();
  return (
    <Sheet>
      <SheetHeader title={t("Notifications")} className="border-b" />
      <div className="grid gap-4 p-4">
        <Toggle
          label={t("A task is assigned to me")}
          checked={preferences.notify_task_assigned}
          onChange={(notify_task_assigned) => set({ notify_task_assigned })}
        />
        <Toggle
          label={t("Somebody comments on my tasks")}
          checked={preferences.notify_task_comments}
          onChange={(notify_task_comments) => set({ notify_task_comments })}
        />
        <Toggle
          label={t("A workflow I started has finished, or got stuck")}
          checked={preferences.notify_workflows}
          onChange={(notify_workflows) => set({ notify_workflows })}
        />
      </div>
    </Sheet>
  );
}

function Appearance() {
  const t = useT();
  const { theme, setTheme } = useTheme();
  return (
    <Sheet>
      <SheetHeader title={t("Appearance")} className="border-b" />
      <div className="p-4">
        <Segments
          label={t("Appearance")}
          value={theme ?? "system"}
          onChange={setTheme}
          options={options(t, THEME)}
        />
      </div>
    </Sheet>
  );
}

const passwords = z.object({
  current: z.string().min(1, says("Please enter your current password.")),
  next: newPassword,
});

function Password() {
  const t = useT();
  const { me } = useSession();
  const form = useForm({ resolver: zodResolver(passwords), defaultValues: { current: "", next: "" } });
  const save = useSaving(
    ({ current, next }: z.output<typeof passwords>) =>
      unwrap(
        api.POST("/api/v1/auth/change-password", {
          body: { current_password: current, new_password: next },
        }),
      ),
    [],
    {
      meta: { quiet: true },
      onSuccess: () => {
        form.reset();
        notify.success(t("Your password is changed. On all other devices you have been signed out."));
      },
    },
  );
  const { errors } = form.formState;
  return (
    <Sheet>
      <SheetHeader title={t("Password")} className="border-b" />
      <form
        noValidate
        method="post"
        onSubmit={form.handleSubmit((values) => !save.isPending && save.mutate(values))}
        className="grid max-w-md gap-4 p-4"
      >
        <input type="email" name="email" autoComplete="username" value={me.user.email} readOnly hidden />
        <Field label={t("Current password")} error={errors.current?.message}>
          {(control) => (
            <Input
              type="password"
              autoComplete="current-password"
              {...control}
              {...form.register("current")}
            />
          )}
        </Field>
        <Field label={t("New password")} hint={t(PASSWORD_HINT)} error={errors.next?.message}>
          {(control) => (
            <Input type="password" autoComplete="new-password" {...control} {...form.register("next")} />
          )}
        </Field>
        <FormError error={save.error} />
        <Button type="submit" aria-disabled={save.isPending} className="justify-self-start">
          {t("Change password")}
        </Button>
      </form>
    </Sheet>
  );
}
