import { Suspense } from "react";

import { AuditLog } from "@/components/admin/audit";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Audit log");

export default function Page() {
  return (
    <Suspense>
      <AuditLog />
    </Suspense>
  );
}
