import type { ReactNode } from "react";

import { ChatInterface } from "@/components/chat-interface";

/**
 * The chat belongs to the layout, not to the pages: when the first message turns "/chat" into
 * "/chat/<id>", nothing is drawn anew in the middle of an answer.
 */
export default function ChatLayout({ children }: { children: ReactNode }) {
  return (
    <>
      <ChatInterface />
      {children}
    </>
  );
}
