import { Suspense } from "react";

import { ClientList } from "@/components/clients/client-list";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Clients");

export default function ClientsPage() {
  return (
    <Suspense>
      <ClientList />
    </Suspense>
  );
}
