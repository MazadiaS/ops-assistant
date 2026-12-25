"use client";

import { EllipsisIcon, MicIcon, PencilIcon, PinIcon, PinOffIcon, Trash2Icon } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";

import { Answers } from "@/components/answers";
import { Lamp } from "@/components/lamp";
import { useT } from "@/components/language";
import { Button } from "@/components/ui/button";
import { Dialog, DialogBody, DialogClose, DialogContent, DialogFooter } from "@/components/ui/dialog";
import { Field } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Menu, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { useRun } from "@/lib/assistant";
import { useChangeConversation, useDeleteConversation } from "@/lib/queries";
import { cn } from "@/lib/utils";
import type { Conversation } from "@/types";

/** The last conversations, in the navigation. The history has all of them. */
export function ConversationList({ conversations }: { conversations: Conversation[] }) {
  return (
    <ul className="grid grid-cols-1 gap-px">
      {conversations.map((conversation) => (
        <Entry key={conversation.id} conversation={conversation} />
      ))}
    </ul>
  );
}

function Entry({ conversation }: { conversation: Conversation }) {
  const isCurrent = usePathname() === `/chat/${conversation.id}`;
  return (
    <li
      className={cn(
        "group relative rounded-md hover:bg-accent has-aria-expanded:bg-accent",
        isCurrent && "bg-card ring-1 ring-border ring-inset hover:bg-card",
      )}
    >
      <Link
        href={`/chat/${conversation.id}`}
        aria-current={isCurrent ? "page" : undefined}
        // The title has the whole line, until the key at its end appears.
        className="flex min-w-0 items-center gap-2 rounded-md py-1.5 pr-2.5 pl-2.5 text-sm group-focus-within:pr-9 group-hover:pr-9 group-has-aria-expanded:pr-9 pointer-coarse:py-2.5 pointer-coarse:pr-12"
      >
        <span className="truncate">{conversation.title}</span>
        <ConversationSigns conversation={conversation} />
      </Link>
      <ConversationMenu
        conversation={conversation}
        className="absolute inset-y-0 right-0.5 my-auto opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 aria-expanded:opacity-100 pointer-coarse:opacity-100"
      />
    </li>
  );
}

/** Whether something happens in it, or waits for a decision. */
export function ConversationSigns({ conversation }: { conversation: Conversation }) {
  const t = useT();
  const run = useRun(conversation.id);
  if (run && run.state !== "failed")
    return (
      <span className="shrink-0">
        <Lamp state="busy" />
        <span className="sr-only">{t("The assistant is working")}</span>
      </span>
    );
  if (conversation.status === "awaiting_approval")
    return (
      <span className="shrink-0" title={t("Needs your OK")}>
        <Lamp state="wait" />
        <span className="sr-only">{t("Needs your OK")}</span>
      </span>
    );
  return (
    <>
      {conversation.pinned && (
        <PinIcon role="img" aria-label={t("Pinned")} className="size-3 shrink-0 text-muted-foreground" />
      )}
      {conversation.channel === "voice" && (
        <MicIcon role="img" aria-label={t("By voice")} className="size-3 shrink-0 text-muted-foreground" />
      )}
    </>
  );
}

export function ConversationMenu({
  conversation,
  className,
}: {
  conversation: Conversation;
  className?: string;
}) {
  const t = useT();
  const [dialog, setDialog] = useState<"rename" | "delete" | null>(null);
  const change = useChangeConversation();
  return (
    <>
      <Menu>
        <MenuTrigger asChild>
          <Button
            variant="ghost"
            size="icon-sm"
            aria-label={t("More for “{title}”", { title: conversation.title })}
            className={className}
          >
            <EllipsisIcon />
          </Button>
        </MenuTrigger>
        <MenuContent>
          <MenuItem
            icon={conversation.pinned ? <PinOffIcon /> : <PinIcon />}
            onSelect={() => change.mutate({ id: conversation.id, pinned: !conversation.pinned })}
          >
            {conversation.pinned ? t("Unpin") : t("Pin")}
          </MenuItem>
          <MenuItem icon={<PencilIcon />} onSelect={() => setDialog("rename")}>
            {t("Rename")}
          </MenuItem>
          <MenuSeparator />
          <MenuItem icon={<Trash2Icon />} danger onSelect={() => setDialog("delete")}>
            {t("Delete")}
          </MenuItem>
        </MenuContent>
      </Menu>
      <Dialog open={dialog === "rename"} onOpenChange={(open) => !open && setDialog(null)}>
        <RenameDialog conversation={conversation} onDone={() => setDialog(null)} />
      </Dialog>
      <Dialog open={dialog === "delete"} onOpenChange={(open) => !open && setDialog(null)}>
        <DeleteDialog conversation={conversation} onDone={() => setDialog(null)} />
      </Dialog>
    </>
  );
}

function RenameDialog({ conversation, onDone }: { conversation: Conversation; onDone: () => void }) {
  const t = useT();
  const [title, setTitle] = useState(conversation.title);
  const change = useChangeConversation();
  return (
    <DialogContent title={t("Rename the conversation")}>
      <form
        onSubmit={(event) => {
          event.preventDefault();
          if (title.trim())
            change.mutate({ id: conversation.id, title: title.trim() }, { onSuccess: onDone });
        }}
      >
        <DialogBody>
          <Field label={t("Title")}>
            {(control) => (
              <Input
                autoFocus
                maxLength={120}
                value={title}
                onChange={(event) => setTitle(event.target.value)}
                {...control}
              />
            )}
          </Field>
        </DialogBody>
        <DialogFooter>
          <DialogClose asChild>
            <Button variant="ghost">{t("Cancel")}</Button>
          </DialogClose>
          <Button type="submit" aria-disabled={!title.trim() || change.isPending}>
            {t("Save")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  );
}

function DeleteDialog({ conversation, onDone }: { conversation: Conversation; onDone: () => void }) {
  const t = useT();
  const remove = useDeleteConversation();
  const router = useRouter();
  const pathname = usePathname();
  return (
    <DialogContent
      title={t("Delete this conversation?")}
      description={t("“{title}” disappears for good. What the assistant did stays in the activity log.", {
        title: conversation.title,
      })}
    >
      <Answers
        yes={t("Delete")}
        isBusy={remove.isPending}
        onYes={() =>
          remove.mutate(conversation.id, {
            onSuccess: () => {
              onDone();
              if (pathname === `/chat/${conversation.id}`) router.push("/chat");
            },
          })
        }
      />
    </DialogContent>
  );
}
