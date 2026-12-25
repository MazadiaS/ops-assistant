import { AdminWorkflows } from "@/components/admin/workflows/list";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Workflows");

export default function Page() {
  return <AdminWorkflows />;
}
