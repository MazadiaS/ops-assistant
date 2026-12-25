import { Suspense } from "react";

import { Overview } from "@/components/admin/overview";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Administration");

export default function Page() {
  return (
    <Suspense>
      <Overview />
    </Suspense>
  );
}
