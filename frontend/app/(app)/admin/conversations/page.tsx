import { Suspense } from "react";

import { AdminConversations } from "@/components/admin/conversations";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("All conversations");

export default function Page() {
  return (
    <Suspense>
      <AdminConversations />
    </Suspense>
  );
}
