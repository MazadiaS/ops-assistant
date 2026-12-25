import { AdminConversationPage } from "@/components/admin/conversation-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Conversation");

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <AdminConversationPage id={(await params).id} />;
}
