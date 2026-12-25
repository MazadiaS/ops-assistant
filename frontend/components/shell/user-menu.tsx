"use client";

import { ChevronsUpDownIcon, LogOutIcon, SettingsIcon } from "lucide-react";
import { useTheme } from "next-themes";
import Link from "next/link";

import { useLanguage, useT } from "@/components/language";
import { LANGUAGE_OPTIONS } from "@/components/language-choice";
import { Avatar } from "@/components/person";
import { Menu, MenuChoice, MenuContent, MenuItem, MenuSeparator, MenuTrigger } from "@/components/ui/menu";
import { api, messageOf, unwrap } from "@/lib/api-client";
import { options, ROLE, THEME } from "@/lib/labels";
import type { Language } from "@/lib/languages";
import { notify } from "@/lib/notify";
import { useSaving } from "@/lib/queries";
import { useKeepInSession, useSession } from "@/lib/session";

export function UserMenu() {
  const t = useT();
  const { me, signOut } = useSession();
  const { theme, setTheme } = useTheme();
  const { language } = useLanguage();
  // The page follows as soon as it is a part of the profile, see lib/session.tsx.
  const save = useSaving(
    (language: Language) => unwrap(api.PATCH("/api/v1/auth/me", { body: { language } })),
    [],
    { onSuccess: useKeepInSession() },
  );
  return (
    <Menu>
      <MenuTrigger className="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left text-sm hover:bg-accent aria-expanded:bg-accent">
        <Avatar name={me.user.full_name} className="size-7 bg-primary text-primary-foreground" />
        <span className="grid min-w-0 flex-1 leading-tight">
          <span className="truncate font-semibold">{me.user.full_name}</span>
          <span className="truncate text-xs text-muted-foreground">{t(ROLE[me.user.role])}</span>
        </span>
        <ChevronsUpDownIcon aria-hidden className="size-4 text-muted-foreground" />
        <span className="sr-only">{t("Your account")}</span>
      </MenuTrigger>
      <MenuContent align="start" side="top" className="w-56">
        <MenuItem asChild>
          <Link href="/account">
            <SettingsIcon /> {t("Your account")}
          </Link>
        </MenuItem>
        <MenuSeparator />
        <MenuChoice
          label={t("Language")}
          value={language}
          onChange={save.mutate}
          options={LANGUAGE_OPTIONS}
        />
        <MenuSeparator />
        <MenuChoice
          label={t("Appearance")}
          value={theme ?? "system"}
          onChange={setTheme}
          options={options(t, THEME)}
        />
        <MenuSeparator />
        <MenuItem
          icon={<LogOutIcon />}
          onSelect={() => void signOut().catch((error) => notify.error(messageOf(error)))}
        >
          {t("Sign out")}
        </MenuItem>
      </MenuContent>
    </Menu>
  );
}
