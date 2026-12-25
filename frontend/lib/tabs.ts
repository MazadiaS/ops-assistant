import { acceptToken } from "@/lib/api-client";
import type { Token } from "@/types";

/**
 * The tabs of a browser share one cookie, and so the person who is signed in. They tell each
 * other when that changes: a tab must not go on showing one person and acting as another.
 */
type News = { type: "signed-out" } | { type: "signed-in"; userId: string };

let channel: BroadcastChannel | null = null;

function line(): BroadcastChannel {
  // Only one for the whole tab: a second one would hear what the first one says.
  return (channel ??= new BroadcastChannel("ops.session"));
}

export function tellOtherTabs(news: News) {
  line().postMessage(news);
}

export function onNewsFromOtherTabs(listener: (news: News) => void): () => void {
  const receive = (event: MessageEvent<News>) => listener(event.data);
  line().addEventListener("message", receive);
  return () => line().removeEventListener("message", receive);
}

/** With the answer to a password or an invitation. */
export function signIn(answer: Token) {
  acceptToken(answer);
  tellOtherTabs({ type: "signed-in", userId: answer.user_id });
}
