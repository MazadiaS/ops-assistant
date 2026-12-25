import { Suspense } from "react";

import { KnowledgeList } from "@/components/knowledge/knowledge-list";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Knowledge");

export default function KnowledgePage() {
  return (
    <Suspense>
      <KnowledgeList />
    </Suspense>
  );
}
