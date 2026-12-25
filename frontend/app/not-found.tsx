import Link from "next/link";

import { Empty } from "@/components/page";
import { Button } from "@/components/ui/button";
import { getT } from "@/lib/server-language";

export default async function NotFound() {
  const t = await getT();
  return (
    <main className="grid min-h-dvh place-items-center">
      <Empty
        title={t("There is no such page")}
        action={
          <Button asChild>
            <Link href="/chat">{t("Go to the assistant")}</Link>
          </Button>
        }
      >
        {t("The address may be old, or misspelled.")}
      </Empty>
    </main>
  );
}
