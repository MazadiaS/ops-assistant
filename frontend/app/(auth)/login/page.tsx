import { cookies } from "next/headers";

import { LoginForm } from "@/components/account/login-form";
import { getT, titled } from "@/lib/server-language";
import { SESSION_HINT } from "@/lib/session-hint";

export const generateMetadata = titled("Sign in");

export default async function LoginPage({
  searchParams,
}: {
  searchParams: Promise<{ next?: string | string[] }>;
}) {
  const { next } = await searchParams;
  const t = await getT();
  return (
    <div className="grid gap-5">
      <h1 className="text-xl">{t("Sign in")}</h1>
      <LoginForm
        next={typeof next === "string" ? next : undefined}
        maybeSignedIn={(await cookies()).has(SESSION_HINT)}
      />
    </div>
  );
}
