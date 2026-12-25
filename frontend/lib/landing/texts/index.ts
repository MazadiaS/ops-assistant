import type { Language } from "@/lib/languages";

import { en, type Texts } from "./en";
import { ru } from "./ru";
import { uz } from "./uz";

export type { Texts };

export const TEXTS: Record<Language, Texts> = { en, ru, uz };
