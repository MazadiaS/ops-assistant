"use client";

import { zodResolver } from "@hookform/resolvers/zod";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { useForm } from "react-hook-form";

import { useLanguage, useT } from "@/components/language";
import { FormError } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { hasCode, publicApi, refreshSession, unwrap } from "@/lib/api-client";
import { useIsReady } from "@/lib/hooks";
import { safeNext } from "@/lib/safe-next";
import { signIn } from "@/lib/tabs";
import { emailAddress, says, z } from "@/lib/validation";

const schema = z.object({
  email: emailAddress,
  password: z.string().min(1, says("Please enter your password.")),
});

export function LoginForm({ next, maybeSignedIn }: { next?: string; maybeSignedIn: boolean }) {
  const t = useT();
  const { chosen } = useLanguage();
  const router = useRouter();
  const [error, setError] = useState<unknown>(null);
  const isReady = useIsReady();
  // No default values: they would replace what somebody typed before the page was ready.
  const form = useForm({ resolver: zodResolver(schema) });
  const { errors, isSubmitting, isSubmitSuccessful } = form.formState;

  const enter = useCallback(() => router.replace(safeNext(next, window.location.origin)), [next, router]);

  useEffect(() => {
    // Somebody who opens this page out of habit does not have to sign in again.
    if (maybeSignedIn)
      refreshSession().then(
        (isSignedIn) => isSignedIn && enter(),
        () => undefined,
      );
  }, [enter, maybeSignedIn]);

  const submit = form.handleSubmit(async (values) => {
    setError(null);
    try {
      // Whoever has just chosen a language here wants it in the application, too.
      const body = { ...values, language: chosen };
      signIn(await unwrap(publicApi.POST("/api/v1/auth/login", { body })));
      enter();
    } catch (problem) {
      setError(problem);
      if (!hasCode(problem, "wrong_credentials")) return;
      form.resetField("password");
      form.setFocus("password");
    }
  });
  // Stays busy until the next page is there.
  const busy = isSubmitting || (isSubmitSuccessful && !error);

  return (
    // Should a browser ever send this by itself, "post" keeps the password out of the address.
    <form method="post" onSubmit={submit} noValidate className="grid gap-4">
      <FormError error={error} />
      <Field label={t("Email")} error={errors.email?.message}>
        {(control) => (
          <Input type="email" autoComplete="username" autoFocus {...control} {...form.register("email")} />
        )}
      </Field>
      <Field label={t("Password")} error={errors.password?.message}>
        {(control) => (
          <Input
            type="password"
            autoComplete="current-password"
            {...control}
            {...form.register("password")}
          />
        )}
      </Field>
      <Button type="submit" size="lg" disabled={busy || !isReady} className="mt-1">
        {busy ? t("Signing in…") : t("Sign in")}
      </Button>
      <p className="text-sm text-muted-foreground">
        {t("No account yet, or forgot your password? Your administrator can send you a link.")}
      </p>
    </form>
  );
}
