"use client";

import { useEffect } from "react";

import { useT } from "@/components/language";
import { Empty } from "@/components/page";
import { Button } from "@/components/ui/button";

/** A mistake of ours on one page. The navigation around it keeps working. */
export default function AppError({ error, reset }: { error: Error; reset: () => void }) {
  const t = useT();
  useEffect(() => console.error(error), [error]);
  return (
    <Empty
      title={t("This page stopped working")}
      action={<Button onClick={reset}>{t("Try again")}</Button>}
      className="pt-32"
    >
      {t(
        "Something unexpected happened. If it happens again, please tell your administrator what you were doing.",
      )}
    </Empty>
  );
}
