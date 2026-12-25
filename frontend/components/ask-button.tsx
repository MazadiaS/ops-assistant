"use client";

import { MessageSquareTextIcon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { useAsk } from "@/lib/assistant";

/** Takes what somebody is looking at to the assistant. */
export function AskButton({ question, children }: { question: string; children: React.ReactNode }) {
  const ask = useAsk();
  return (
    <Button variant="outline" onClick={() => ask(question)}>
      <MessageSquareTextIcon /> {children}
    </Button>
  );
}
