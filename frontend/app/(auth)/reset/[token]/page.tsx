import { ResetForm } from "@/components/account/reset-form";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("New password", { referrer: "no-referrer" });

export default async function ResetPage({ params }: { params: Promise<{ token: string }> }) {
  return <ResetForm token={(await params).token} />;
}
