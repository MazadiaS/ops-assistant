import { People } from "@/components/admin/people";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("People");

export default function Page() {
  return <People />;
}
