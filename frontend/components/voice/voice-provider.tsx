"use client";

import { createContext, useContext, useEffect, useState, useSyncExternalStore, type ReactNode } from "react";

import { useAssistantRuns } from "@/lib/assistant";
import { Voice, type VoiceView } from "@/lib/voice";

const VoiceContext = createContext<Voice | null>(null);

/** Above the pages: a conversation goes on while the person looks at something else. */
export function VoiceProvider({ children }: { children: ReactNode }) {
  const runs = useAssistantRuns();
  const [voice] = useState(() => new Voice(runs));
  useEffect(() => voice.end, [voice]);
  return <VoiceContext.Provider value={voice}>{children}</VoiceContext.Provider>;
}

export function useVoice(): Voice {
  const voice = useContext(VoiceContext);
  if (!voice) throw new Error("useVoice needs a VoiceProvider above it");
  return voice;
}

/** What there is to see of the conversation, or null when there is none. */
export function useVoiceView(): VoiceView | null {
  const voice = useVoice();
  return useSyncExternalStore(voice.subscribe, voice.get, () => null);
}
