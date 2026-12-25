import { Permissions } from "@/components/admin/permissions";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Permissions");

export default function Page() {
  return <Permissions />;
}
