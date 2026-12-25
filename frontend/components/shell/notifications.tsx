"use client";

import { BellIcon } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useT } from "@/components/language";
import { Empty, Loading } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { api, unwrap } from "@/lib/api-client";
import { useNotifications, useSaving } from "@/lib/queries";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";
import type { Notification } from "@/types";

export function Notifications() {
  const t = useT();
  const [open, setOpen] = useState(false);
  const router = useRouter();
  const list = useNotifications();
  const read = useSaving(
    (id: string | null) => unwrap(api.POST("/api/v1/notifications/read", { body: { notification_id: id } })),
    ["notifications"],
  );
  const unread = list.data?.unread ?? 0;

  function follow(notification: Notification) {
    setOpen(false);
    if (!notification.read_at) read.mutate(notification.id);
    if (notification.link) router.push(notification.link);
  }

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          variant="ghost"
          size="icon-sm"
          aria-label={
            unread
              ? t("Notifications, {number} new", { number: unread > 9 ? "9+" : unread })
              : t("Notifications")
          }
          className="relative"
        >
          <BellIcon />
          {unread > 0 && (
            <span
              aria-hidden
              className="absolute top-0 left-1/2 ml-0.5 grid h-3.5 min-w-3.5 place-items-center rounded-full bg-primary px-[3px] text-[0.6rem] leading-none font-bold text-primary-foreground tabular-nums ring-2 ring-background"
            >
              {unread > 9 ? "9+" : unread}
            </span>
          )}
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-88 max-w-[calc(100vw-1.5rem)] p-0">
        <div className="flex items-center justify-between gap-3 border-b px-4 py-2.5">
          <h2 className="text-sm">{t("Notifications")}</h2>
          {unread > 0 && (
            <Button variant="link" size="sm" onClick={() => read.mutate(null)}>
              {t("Mark all as read")}
            </Button>
          )}
        </div>
        <div className="max-h-96 overflow-y-auto">
          {!list.data ? (
            <Loading rows={3} />
          ) : list.data.items.length === 0 ? (
            <Empty title={t("Nothing new")} className="py-8">
              {t("You will hear about tasks for you, comments and finished workflows.")}
            </Empty>
          ) : (
            <ul>
              {list.data.items.map((notification) => (
                <Entry
                  key={notification.id}
                  notification={notification}
                  onOpen={() => follow(notification)}
                />
              ))}
            </ul>
          )}
        </div>
      </PopoverContent>
    </Popover>
  );
}

function Entry({ notification, onOpen }: { notification: Notification; onOpen: () => void }) {
  const t = useT();
  const time = useTime();
  const isNew = !notification.read_at;
  return (
    <li className="border-b last:border-b-0">
      <button
        type="button"
        onClick={onOpen}
        className="flex w-full items-start gap-3 px-4 py-3 text-left hover:bg-accent focus-visible:-outline-offset-2"
      >
        <span
          aria-hidden
          className={cn("mt-1.5 size-2 shrink-0 rounded-full", isNew ? "bg-primary" : "bg-transparent")}
        />
        <span className="grid min-w-0 flex-1 gap-0.5">
          <span className={cn("wrap-anywhere", isNew && "font-semibold")}>
            {isNew && <span className="sr-only">{t("New:")} </span>}
            {notification.title}
          </span>
          {notification.body && (
            <span className="line-clamp-2 text-muted-foreground wrap-anywhere">{notification.body}</span>
          )}
          <span className="text-xs text-muted-foreground">{time.ago(notification.created_at)}</span>
        </span>
      </button>
    </li>
  );
}
