import { AccountPage } from "@/components/account/account-page";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Your account");

export default function Page() {
  return <AccountPage />;
}
