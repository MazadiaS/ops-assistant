import { Suspense } from "react";

import { DocumentPage } from "@/components/knowledge/document-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Document");

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <Suspense>
      <DocumentPage id={id} />
    </Suspense>
  );
}
