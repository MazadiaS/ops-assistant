import { notFound } from "next/navigation";

import { GoOnIn } from "@/components/landing/go-on-in";
import { landingMetadata, LandingPage } from "@/components/landing/page";
import { isLanguage } from "@/lib/languages";

type Props = { params: Promise<{ language: string }> };

/** Any other word in this place is an address that does not exist. */
export async function generateMetadata({ params }: Props) {
  const { language } = await params;
  return isLanguage(language) ? landingMetadata(language) : {};
}

export default async function Page({ params }: Props) {
  const { language } = await params;
  if (!isLanguage(language)) notFound();
  return (
    <>
      <GoOnIn language={language} />
      <LandingPage language={language} />
    </>
  );
}
