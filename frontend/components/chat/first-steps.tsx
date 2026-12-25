"use client";

import Link from "next/link";
import { useEffect } from "react";

import { Lamp } from "@/components/lamp";
import { useT } from "@/components/language";
import { Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { useClients, useColleagues, useDocuments, useTeams } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { useStored } from "@/lib/stored";

/** What a new installation still needs, for whoever sets it up. Once everything is there, it never comes back. */
export function FirstSteps() {
  const { isAtLeast } = useSession();
  const [over, setOver] = useStored("ops-first-steps");
  return isAtLeast("admin") && !over ? <Steps onOver={() => setOver("over")} /> : null;
}

function Steps({ onOver }: { onOver: () => void }) {
  const t = useT();
  const teams = useTeams().data;
  const colleagues = useColleagues().data;
  const clients = useClients({ limit: 1 }).data;
  const documents = useDocuments({ limit: 1 }).data;
  const isKnown = Boolean(teams && colleagues && clients && documents);
  const steps = [
    {
      title: t("Create a team"),
      why: t("Clients and tasks belong to one, and everybody sees those of their own teams."),
      href: "/admin/people",
      isDone: Boolean(teams?.length),
    },
    {
      title: t("Add your clients"),
      why: t("With the names people really use for them, so that the assistant understands who is meant."),
      href: "/clients",
      isDone: Boolean(clients?.total),
    },
    {
      title: t("Upload runbooks and policies"),
      why: t("The assistant answers from them, and says where it found something."),
      href: "/knowledge",
      isDone: Boolean(documents?.total),
    },
    {
      title: t("Invite your colleagues"),
      why: t("What the assistant may do for them is decided under Administration → Permissions."),
      href: "/admin/people",
      isDone: (colleagues?.length ?? 0) > 1,
    },
  ];
  const isComplete = isKnown && steps.every(({ isDone }) => isDone);
  useEffect(() => {
    if (isComplete) onOver();
  }, [isComplete, onOver]);

  // Nothing appears and vanishes again while it is still being found out.
  if (!isKnown || isComplete) return null;
  return (
    <Sheet>
      <SheetHeader
        title={t("First steps")}
        actions={
          <Button variant="ghost" size="sm" onClick={onOver}>
            {t("Hide")}
          </Button>
        }
      />
      <ol className="grid gap-3 px-4 pb-4">
        {steps.map(({ title, why, href, isDone }) => (
          <li key={title} className="flex items-start gap-3 text-sm">
            <Lamp state={isDone ? "done" : "off"} className="mt-0.75" />
            <div className="grid gap-0.5">
              {isDone ? (
                <span className="font-semibold text-muted-foreground">
                  {title}
                  <span className="sr-only"> {t("(done)")}</span>
                </span>
              ) : (
                <>
                  <Link
                    href={href}
                    className="w-fit rounded-xs font-semibold text-primary underline-offset-3 hover:underline"
                  >
                    {title}
                  </Link>
                  <span className="text-muted-foreground">{why}</span>
                </>
              )}
            </div>
          </li>
        ))}
      </ol>
    </Sheet>
  );
}
