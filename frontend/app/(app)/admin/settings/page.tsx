import { Settings } from "@/components/admin/settings";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Settings");

export default function Page() {
  return <Settings />;
}
