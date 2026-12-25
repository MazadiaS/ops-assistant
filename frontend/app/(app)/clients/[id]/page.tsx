import { ClientPage } from "@/components/clients/client-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Client");

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <ClientPage id={(await params).id} />;
}
