import { InvitationForm } from "@/components/account/invitation-form";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Join", { referrer: "no-referrer" });

export default async function InvitationPage({ params }: { params: Promise<{ token: string }> }) {
  return <InvitationForm token={(await params).token} />;
}
