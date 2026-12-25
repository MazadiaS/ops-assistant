import { Suspense } from "react";

import { WorkflowList } from "@/components/workflows/workflow-list";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Workflows");

export default function Page() {
  return (
    <Suspense>
      <WorkflowList />
    </Suspense>
  );
}
