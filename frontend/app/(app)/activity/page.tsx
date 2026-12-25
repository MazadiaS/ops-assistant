import { Suspense } from "react";

import { ActivityPage } from "@/components/activity/activity-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Activity");

export default function Page() {
  return (
    <Suspense>
      <ActivityPage />
    </Suspense>
  );
}
