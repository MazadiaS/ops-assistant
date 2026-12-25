"use client";

import {
  createContext,
  useCallback,
  useContext,
  useState,
  useSyncExternalStore,
  type ReactNode,
} from "react";

import { changed, isOvertaken } from "@/lib/changes";
import { useSession } from "@/lib/session";
import { Store } from "@/lib/store";

const PLACE = "ops.drafts";

type Stored = { owner: string; drafts: Record<string, unknown> };

/**
 * What somebody has typed but not sent. It outlives the page it was typed in, and
 * also a session that ends meanwhile: the storage of the tab keeps it until the same person has
 * signed in again. Nobody else gets to see it, and with the tab it is gone.
 */
export class Drafts extends Store {
  private drafts: Map<string, unknown>;

  constructor(private owner: string) {
    super();
    this.drafts = new Map(Object.entries(restore(owner)));
  }

  get<T = string>(name: string): T | undefined {
    return this.drafts.get(name) as T | undefined;
  }

  /** An empty text is no draft. */
  set(name: string, draft: unknown) {
    if (draft === undefined || draft === "") this.drafts.delete(name);
    else this.drafts.set(name, draft);
    try {
      const stored: Stored = { owner: this.owner, drafts: Object.fromEntries(this.drafts) };
      sessionStorage.setItem(PLACE, JSON.stringify(stored));
    } catch {
      // The storage is full or switched off. In memory the text is still there.
    }
    // At once, or the cursor would jump to the end while somebody types.
    this.tell();
  }
}

function restore(owner: string): Stored["drafts"] {
  try {
    const stored = JSON.parse(sessionStorage.getItem(PLACE) ?? "null") as Stored | null;
    if (stored?.owner === owner) return stored.drafts;
    sessionStorage.removeItem(PLACE);
    return {};
  } catch {
    return {};
  }
}

const DraftsContext = createContext<Drafts | null>(null);

export function DraftsProvider({ children }: { children: ReactNode }) {
  const { me } = useSession();
  const [drafts] = useState(() => new Drafts(me.user.id));
  return <DraftsContext.Provider value={drafts}>{children}</DraftsContext.Provider>;
}

export function useDrafts(): Drafts {
  const drafts = useContext(DraftsContext);
  if (!drafts) throw new Error("useDrafts needs a DraftsProvider above it");
  return drafts;
}

export function useDraftOf<T>(name: string) {
  const drafts = useDrafts();
  const draft = useSyncExternalStore(
    drafts.subscribe,
    () => drafts.get<T>(name),
    () => undefined,
  );
  const change = useCallback(
    (next: T | undefined | ((now: T | undefined) => T | undefined)) =>
      drafts.set(name, next instanceof Function ? next(drafts.get<T>(name)) : next),
    [drafts, name],
  );
  return [draft, change] as const;
}

export function useDraft(name: string) {
  const [text = "", change] = useDraftOf<string>(name);
  return [text, change] as const;
}

/**
 * A field whose text is sent away. It is free again at once, for the next one. If sending fails, the text
 * comes back, above what has been written meanwhile.
 */
export function useOutgoing(name: string) {
  const [text, change] = useDraft(name);
  return {
    text,
    change,
    take() {
      change("");
      return text.trim();
    },
    giveBack: (sent: string) => change((now) => [sent, now].filter(Boolean).join("\n\n")),
  };
}

/**
 * Changes to something that exists already, until they are saved. Only what is different is kept.
 * Everything else follows what colleagues do meanwhile.
 */
export function useChanges<T extends object>(name: string, saved: T) {
  const [draft, setDraft] = useDraftOf<{ before: Partial<T>; after: Partial<T> }>(name);
  const value = { ...saved, ...draft?.after };
  return {
    value,
    isChanged: Object.keys(changed(saved, value)).length > 0,
    isOvertaken: isOvertaken({ ...saved, ...draft?.before }, saved, value),
    change: (part: Partial<T>) =>
      setDraft((now) => {
        const after = changed(saved, { ...saved, ...now?.after, ...part });
        // What was there when they began with each of them.
        const seen = { ...saved, ...now?.before };
        const names = Object.keys(after) as (keyof T)[];
        return { before: Object.fromEntries(names.map((name) => [name, seen[name]])) as Partial<T>, after };
      }),
    forget: () => setDraft(undefined),
  };
}
