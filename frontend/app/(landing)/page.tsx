import { landingMetadata, LandingPage } from "@/components/landing/page";
import { pageLanguage } from "@/lib/server-language";

/** The middleware sends everybody who is signed in on to the chat, and has chosen a language for the others. */
export const generateMetadata = async () => landingMetadata(await pageLanguage());

export default async function Page() {
  return <LandingPage language={await pageLanguage()} />;
}
