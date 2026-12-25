import type { ReactNode } from "react";

import { Lamp, type LampState } from "@/components/lamp";
import { useT } from "@/components/language";
import { cn } from "@/lib/utils";
import type { Fact } from "@/types";

type Change = Pick<Fact, "label" | "value"> & { before?: string | null };

/** The sheet for something that needs an OK. Around the content, because the application lets it move in. */
export const PROPOSAL = "overflow-hidden rounded-lg border border-wait bg-wait-soft";

/** What exactly the assistant wants to do. The keys to decide about it come as children. */
export function Proposal({
  titleId,
  lamp = "wait",
  words,
  title,
  reason,
  facts,
  children,
}: {
  titleId: string;
  lamp?: LampState;
  /** What the lamp says. */
  words: string;
  title: string;
  reason?: string | null;
  facts: Change[];
  children?: ReactNode;
}) {
  return (
    <>
      <div className="grid gap-3 p-4">
        <div className="grid gap-1">
          <p
            className={cn(
              "flex items-center gap-2 text-sm font-semibold",
              lamp === "wait" && "text-wait-ink",
            )}
          >
            <Lamp state={lamp} />
            {words}
          </p>
          <h2 id={titleId} className="text-base wrap-anywhere">
            {title}
          </h2>
          {reason && <p className="text-sm font-semibold wrap-anywhere">{reason}</p>}
        </div>
        {facts.length > 0 && <Changes facts={facts} />}
      </div>
      {children && <div className="flex flex-wrap items-center gap-2 px-4 pb-4">{children}</div>}
    </>
  );
}

/** What will be different afterwards, in words. */
export function Changes({ facts }: { facts: Change[] }) {
  const t = useT();
  return (
    <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1 text-sm">
      {facts.map((fact) => (
        <div key={fact.label} className="contents">
          <dt className="text-muted-foreground">{fact.label}</dt>
          <dd className="min-w-0 whitespace-pre-wrap wrap-anywhere">
            {fact.before != null && (
              <>
                <s className="text-muted-foreground">
                  <span className="sr-only">{t("before:")} </span>
                  {fact.before}
                </s>
                <span aria-hidden> → </span>
                <span className="sr-only">{t(", afterwards:")} </span>
              </>
            )}
            <span className="font-semibold">{fact.value}</span>
          </dd>
        </div>
      ))}
    </dl>
  );
}
