import { AssistantEditor } from "@/components/admin/assistant/editor";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Assistant");

export default function Page() {
  return <AssistantEditor />;
}
