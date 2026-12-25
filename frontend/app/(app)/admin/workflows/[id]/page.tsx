import { WorkflowEditor } from "@/components/admin/workflows/editor";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Edit a workflow");

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return <WorkflowEditor key={id} id={id === "new" ? null : id} />;
}
