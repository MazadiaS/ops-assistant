"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useMutation, useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { useForm } from "react-hook-form";

import { LinkProblem } from "@/components/account/link-problem";
import { useT } from "@/components/language";
import { FormError, Loading } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { publicApi, unwrap } from "@/lib/api-client";
import { newPassword, PASSWORD_HINT, z } from "@/lib/validation";

const schema = z.object({ password: newPassword });

/** Behind the link an administrator sends to somebody who forgot their password. */
export function ResetForm({ token }: { token: string }) {
  const t = useT();
  const path = { token };
  const link = useQuery({
    queryKey: ["password-reset", token],
    queryFn: ({ signal }) =>
      unwrap(publicApi.GET("/api/v1/auth/password-resets/{token}", { params: { path }, signal })),
    // It works once. Asking again after that would replace the good news with an error.
    refetchOnWindowFocus: false,
    refetchOnReconnect: false,
    staleTime: Infinity,
  });
  const form = useForm({ resolver: zodResolver(schema), defaultValues: { password: "" } });
  const reset = useMutation({
    mutationFn: (body: z.output<typeof schema>) =>
      unwrap(publicApi.POST("/api/v1/auth/password-resets/{token}", { params: { path }, body })),
    meta: { quiet: true },
  });

  if (link.isError) return <LinkProblem error={link.error} onRetry={() => void link.refetch()} />;
  if (!link.data) return <Loading rows={2} className="p-0" />;
  if (reset.isSuccess) {
    return (
      <div className="grid gap-4">
        <h1 className="text-xl">{t("Your password is changed")}</h1>
        <p className="text-sm text-muted-foreground">
          {t("Sign in with the new one. On all other devices you have been signed out.")}
        </p>
        <Button asChild size="lg">
          <Link href="/login">{t("Sign in")}</Link>
        </Button>
      </div>
    );
  }
  return (
    <div className="grid gap-5">
      <div className="grid gap-1.5">
        <h1 className="text-xl">{t("Choose a new password")}</h1>
        <p className="text-sm text-muted-foreground">
          {t.rich("For {email}.", {
            email: <strong className="break-all text-foreground">{link.data.email}</strong>,
          })}
        </p>
      </div>
      <form
        method="post"
        onSubmit={form.handleSubmit((values) => reset.mutate(values))}
        noValidate
        className="grid gap-4"
      >
        <FormError error={reset.error} />
        {/* Tells password managers which account the new password belongs to. */}
        <input type="email" name="email" autoComplete="username" value={link.data.email} readOnly hidden />
        <Field
          label={t("New password")}
          error={form.formState.errors.password?.message}
          hint={t(PASSWORD_HINT)}
        >
          {(control) => (
            <Input
              type="password"
              autoComplete="new-password"
              autoFocus
              {...control}
              {...form.register("password")}
            />
          )}
        </Field>
        <Button type="submit" size="lg" disabled={reset.isPending} className="mt-1">
          {reset.isPending ? t("Saving…") : t("Change password")}
        </Button>
      </form>
    </div>
  );
}
