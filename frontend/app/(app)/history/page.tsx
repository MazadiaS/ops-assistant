import { Suspense } from "react";

import { HistoryPage } from "@/components/history-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Conversations");

export default function Page() {
  return (
    <Suspense>
      <HistoryPage />
    </Suspense>
  );
}
