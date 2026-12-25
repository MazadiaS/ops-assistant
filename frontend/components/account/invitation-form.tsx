"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery } from "@tanstack/react-query";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useForm } from "react-hook-form";

import { LinkProblem } from "@/components/account/link-problem";
import { useLanguage, useT } from "@/components/language";
import { FormError, Loading } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { publicApi, unwrap } from "@/lib/api-client";
import { ROLE } from "@/lib/labels";
import { signIn } from "@/lib/tabs";
import { newPassword, optional, PASSWORD_HINT, required, z } from "@/lib/validation";

const schema = z.object({
  full_name: required("Please enter your name.", 120),
  job_title: optional(120),
  password: newPassword,
});

export function InvitationForm({ token }: { token: string }) {
  const t = useT();
  const { chosen } = useLanguage();
  const router = useRouter();
  const [error, setError] = useState<unknown>(null);
  const path = { token };
  const invitation = useQuery({
    queryKey: ["invitation", token],
    queryFn: ({ signal }) =>
      unwrap(publicApi.GET("/api/v1/auth/invitations/{token}", { params: { path }, signal })),
    // It works once. Asking again after that would put an error over the way into the application.
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    staleTime: Infinity,
  });
  const form = useForm({
    resolver: zodResolver(schema),
    defaultValues: { full_name: "", job_title: "", password: "" },
  });
  const { errors, isSubmitting, isSubmitSuccessful } = form.formState;

  const submit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      const { timeZone: timezone } = Intl.DateTimeFormat().resolvedOptions();
      const body = { ...values, timezone, language: chosen };
      signIn(
        await unwrap(publicApi.POST("/api/v1/auth/invitations/{token}/accept", { params: { path }, body })),
      );
      router.replace("/chat");
    } catch (problem) {
      setError(problem);
    }
  });
  const busy = isSubmitting || (isSubmitSuccessful && !error);

  if (invitation.isError)
    return <LinkProblem error={invitation.error} onRetry={() => void invitation.refetch()} />;
  if (!invitation.data) return <Loading rows={3} className="p-0" />;
  const { company_name, email, role } = invitation.data;
  return (
    <div className="grid gap-5">
      <div className="grid gap-1.5">
        <h1 className="text-xl">{t("Join {company}", { company: company_name })}</h1>
        <p className="text-sm text-muted-foreground">
          {t.rich("You will sign in as {email}. Your role is {role}.", {
            email: <strong className="break-all text-foreground">{email}</strong>,
            role: t(ROLE[role]).toLowerCase(),
          })}
        </p>
      </div>
      <form method="post" onSubmit={submit} noValidate className="grid gap-4">
        <FormError error={error} />
        {/* Tells password managers which account the new password belongs to. */}
        <input type="email" name="email" autoComplete="username" value={email} readOnly hidden />
        <Field label={t("Your name")} error={errors.full_name?.message}>
          {(control) => <Input autoComplete="name" autoFocus {...control} {...form.register("full_name")} />}
        </Field>
        <Field label={t("Job title")} hint={t("Optional")} error={errors.job_title?.message}>
          {(control) => (
            <Input autoComplete="organization-title" {...control} {...form.register("job_title")} />
          )}
        </Field>
        <Field label={t("Choose a password")} error={errors.password?.message} hint={t(PASSWORD_HINT)}>
          {(control) => (
            <Input type="password" autoComplete="new-password" {...control} {...form.register("password")} />
          )}
        </Field>
        <Button type="submit" size="lg" disabled={busy} className="mt-1">
          {busy ? t("Creating your account…") : t("Create account")}
        </Button>
      </form>
    </div>
  );
}
