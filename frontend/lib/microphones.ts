"use client";

import { useEffect, useState } from "react";

import { useStored } from "@/lib/stored";

/** The microphone that was chosen on this device. */
export const useChosenMicrophone = () => useStored("ops-microphone");

export type Microphone = { id: string; name: string };

/** The microphones that are connected. Browsers name them only after the page was allowed to use one. */
export function useMicrophones(isAllowed: boolean): Microphone[] {
  const [found, setFound] = useState<Microphone[]>([]);
  useEffect(() => {
    if (!isAllowed || !navigator.mediaDevices?.enumerateDevices) return;
    let isGone = false;
    const look = async () => {
      const devices = await navigator.mediaDevices.enumerateDevices().catch(() => []);
      if (isGone) return;
      setFound(
        devices
          .filter(
            ({ kind, deviceId, label }) =>
              kind === "audioinput" && deviceId && deviceId !== "default" && label,
          )
          .map(({ deviceId, label }) => ({
            id: deviceId,
            name: label.replace(/\s*\([0-9a-f]{4}:[0-9a-f]{4}\)$/, ""),
          })),
      );
    };
    void look();
    navigator.mediaDevices.addEventListener("devicechange", look);
    return () => {
      isGone = true;
      navigator.mediaDevices.removeEventListener("devicechange", look);
    };
  }, [isAllowed]);
  return found;
}
