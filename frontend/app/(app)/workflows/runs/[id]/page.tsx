import { RunPage } from "@/components/workflows/run-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Workflow");

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <RunPage id={(await params).id} />;
}
