import Link from "next/link";

import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { ApiError, messageOf } from "@/lib/api-client";

/** An invitation or a link for a new password that cannot be used. */
export function LinkProblem({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const t = useT();
  const isOver = error instanceof ApiError && error.status >= 400 && error.status < 500;
  return (
    <div className="grid gap-4">
      <h1 className="text-xl">
        {isOver ? t("This link does not work anymore") : t("This could not be loaded")}
      </h1>
      <p role="alert" className="text-sm text-muted-foreground">
        {messageOf(error)}
      </p>
      {isOver ? (
        <Button asChild variant="outline" className="justify-self-start">
          <Link href="/login">{t("Go to the sign-in page")}</Link>
        </Button>
      ) : (
        <Button variant="outline" onClick={onRetry} className="justify-self-start">
          {t("Try again")}
        </Button>
      )}
    </div>
  );
}
