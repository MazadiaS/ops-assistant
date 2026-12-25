import { Suspense } from "react";

import { VoiceRoom } from "@/components/voice/voice-room";
import { titled } from "@/lib/server-language";

export const generateMetadata = titled("Talk");

export default function VoicePage() {
  return (
    <Suspense>
      <VoiceRoom />
    </Suspense>
  );
}
