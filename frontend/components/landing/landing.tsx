import Link from "next/link";
import type { ReactNode } from "react";

import { Lamp, type LampState } from "@/components/lamp";
import { Replay } from "@/components/landing/replay";
import { Mark } from "@/components/shell/brand";
import { SignalLine } from "@/components/signal-line";
import { Button } from "@/components/ui/button";
import { PAUSE } from "@/lib/landing/recording";
import { TEXTS, type Texts } from "@/lib/landing/texts";
import { LANGUAGE_NAMES, LANGUAGES, type Language } from "@/lib/languages";
import { cn } from "@/lib/utils";

/** What visitors see who are not signed in: what this is, with nothing on it that is not real. */
export function Landing({ language, isSignedIn }: { language: Language; isSignedIn: boolean }) {
  const words = TEXTS[language];
  const enter = isSignedIn
    ? { href: "/chat", label: words.header.open }
    : { href: "/login", label: words.header.signIn };
  return (
    <>
      <header className={cn(FRAME, "flex items-center gap-3 py-4 sm:gap-5")}>
        <p className="mr-auto flex items-center gap-2.5 text-lg font-bold tracking-tight">
          <Mark className="size-9" />
          <span className="max-[26rem]:sr-only">Ops Assistant</span>
        </p>
        <LanguageSwitch current={language} label={words.header.language} />
        <Button asChild>
          <Link href={enter.href}>{enter.label}</Link>
        </Button>
      </header>

      <main>
        <div className={cn(FRAME, "pt-8 pb-24 sm:pt-12 lg:pb-32")}>
          <div className="grid gap-x-12 gap-y-6 xl:grid-cols-[auto_minmax(0,1fr)] xl:items-end">
            <h1 className="text-[clamp(2.5rem,1rem+6.4vw,4.75rem)] leading-none font-extrabold tracking-[-0.035em]">
              {words.hero.title.map((line) => (
                <span key={line} className="block xl:whitespace-nowrap">
                  {line}
                </span>
              ))}
            </h1>
            <p className="max-w-2xl text-lg leading-normal text-pretty xl:pb-1.5">{words.hero.text}</p>
          </div>
          <Replay words={words.replay} className="mt-6" />
        </div>

        <Chapter title={words.chat.title} text={words.chat.text}>
          <Shot name={`chat-${language}`} alt={words.chat.picture} />
          <dl className="mt-10 grid gap-x-10 gap-y-7 md:grid-cols-3">
            {words.chat.facts.map(({ title, text }) => (
              <div key={title} className="grid content-start gap-1.5">
                <dt className="text-lg font-bold tracking-tight">{title}</dt>
                <dd className="text-pretty text-muted-foreground">{text}</dd>
              </div>
            ))}
          </dl>
        </Chapter>

        <Voice words={words.voice} language={language} />

        <Chapter title={words.permissions.title} text={words.permissions.text}>
          <div className="grid items-start gap-10 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.9fr)] lg:gap-14">
            <div className="grid gap-8">
              <Abilities state="done" {...words.permissions.onItsOwn} />
              <Abilities state="wait" {...words.permissions.asksFirst} />
              <p className="text-pretty text-muted-foreground">{words.permissions.more}</p>
            </div>
            <Shot name={`permissions-${language}`} alt={words.permissions.picture} />
          </div>
        </Chapter>

        <Building words={words.building} language={language} />

        <section className={cn(FRAME, "grid justify-items-start gap-5 pb-24")}>
          <SignalLine state="waiting" className="h-14" />
          <h2 className={TITLE}>{words.closing.title}</h2>
          <p className="max-w-xl text-lg text-pretty text-muted-foreground">{words.closing.text}</p>
          <Button asChild size="lg">
            <Link href={enter.href}>{enter.label}</Link>
          </Button>
        </section>
      </main>

      <footer className="border-t">
        <div className={cn(FRAME, "grid gap-1.5 py-8 text-sm text-pretty text-muted-foreground")}>
          <p>{words.footer.invented}</p>
          <p>
            <WithLinks text={words.footer.voices} />
          </p>
        </div>
      </footer>
    </>
  );
}

const FRAME = "mx-auto w-full max-w-6xl px-5 sm:px-8";
const TITLE = "text-[clamp(1.9rem,1.3rem+2.4vw,3.1rem)] leading-[1.05] tracking-[-0.025em] text-balance";

function LanguageSwitch({ current, label }: { current: Language; label: string }) {
  return (
    <nav aria-label={label} className="flex rounded-md bg-secondary p-0.5 ring-1 ring-border ring-inset">
      {LANGUAGES.map((language) => (
        <Link
          key={language}
          href={`/${language}`}
          hrefLang={language}
          lang={language}
          aria-current={language === current ? "page" : undefined}
          className="flex h-8 items-center rounded-[4px] px-2.5 text-sm font-semibold text-muted-foreground transition-colors hover:text-foreground aria-[current=page]:bg-card aria-[current=page]:text-foreground aria-[current=page]:shadow-[inset_0_-2px_0_var(--edge-soft),0_0_0_1px_var(--border)] pointer-coarse:h-10 sm:px-3"
        >
          <span aria-hidden className="uppercase md:hidden">
            {language}
          </span>
          <span className="max-md:sr-only">{LANGUAGE_NAMES[language]}</span>
        </Link>
      ))}
    </nav>
  );
}

function Chapter({ title, text, children }: { title: string; text: string; children: ReactNode }) {
  return (
    <section className={cn(FRAME, "pb-24 lg:pb-32")}>
      <div className="mb-10 grid gap-x-12 gap-y-4 lg:grid-cols-2">
        <h2 className={TITLE}>{title}</h2>
        <p className="max-w-xl text-lg text-pretty text-muted-foreground lg:pt-1.5">{text}</p>
      </div>
      {children}
    </section>
  );
}

/** A picture of the application, for a large and a small screen, by day and by night. See scripts/pictures.mjs. */
function Shot({ name, alt }: { name: string; alt: string }) {
  return ["light", "dark"].map((theme) => (
    <picture key={theme} className={theme === "light" ? "dark:hidden" : "hidden dark:block"}>
      <source
        media="(max-width: 639px)"
        srcSet={`/landing/${name}-narrow-${theme}.webp`}
        width={975}
        height={1950}
      />
      <img
        src={`/landing/${name}-wide-${theme}.webp`}
        width={2100}
        height={1540}
        alt={alt}
        loading="lazy"
        decoding="async"
        className={PICTURE}
      />
    </picture>
  ));
}
const PICTURE = "h-auto w-full rounded-xl shadow-raised ring-1 ring-border";

/** The night shift. */
function Voice({ words, language }: { words: Texts["voice"]; language: Language }) {
  return (
    <section className="dark mb-24 border-y bg-background text-foreground lg:mb-32">
      <div
        className={cn(
          FRAME,
          "grid items-center gap-x-16 gap-y-12 py-20 lg:grid-cols-[minmax(0,1fr)_20rem] lg:py-24",
        )}
      >
        <div className="grid gap-5">
          <h2 className={TITLE}>{words.title}</h2>
          <p className="max-w-xl text-lg text-pretty">{words.text}</p>
          <p className="max-w-xl text-pretty text-muted-foreground">{words.history}</p>
          <p className="max-w-xl text-pretty text-muted-foreground">{words.language}</p>
        </div>
        <picture className="mx-auto w-full max-w-80">
          <img
            src={`/landing/voice-${language}.webp`}
            width={975}
            height={1950}
            alt={words.picture}
            loading="lazy"
            decoding="async"
            className={cn(PICTURE, "rounded-[1.75rem]")}
          />
        </picture>
      </div>
    </section>
  );
}

function Abilities({ state, title, items }: { state: LampState; title: string; items: string[] }) {
  return (
    <div className="grid gap-2.5">
      <h3 className="text-lg">{title}</h3>
      <ul className="grid gap-2">
        {items.map((item) => (
          <li key={item} className="flex gap-2.5">
            <Lamp state={state} className="mt-[0.3rem]" />
            {item}
          </li>
        ))}
      </ul>
    </div>
  );
}

const BEGIN = PAUSE[0].from;
const DURATION = PAUSE.at(-1)!.to - BEGIN;

function Building({ words, language }: { words: Texts["building"]; language: Language }) {
  const number = (value: number, digits: number) =>
    value.toLocaleString(language, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return (
    <Chapter title={words.title} text={words.text.replace("{seconds}", number(DURATION, 1))}>
      <ol className="grid gap-4 border-t pt-6 lg:gap-3">
        {PAUSE.map(({ what, from, to, isModel }) => (
          <li
            key={what}
            className="grid grid-cols-[minmax(0,1fr)_auto] items-center gap-x-6 gap-y-1.5 lg:grid-cols-[22rem_minmax(0,1fr)_4.5rem]"
          >
            <span>{words.pause[what]}</span>
            <span className="text-right font-mono text-sm tabular-nums lg:order-3">
              {number(to - from, 2)} <span className="font-sans">{words.seconds}</span>
            </span>
            <span aria-hidden className="relative h-3 max-lg:col-span-2">
              <span
                className={cn("absolute inset-y-0 rounded-xs", isModel ? "bg-chart-rest" : "bg-primary")}
                style={{
                  left: `${((from - BEGIN) / DURATION) * 100}%`,
                  width: `max(3px, ${((to - from) / DURATION) * 100}%)`,
                }}
              />
            </span>
          </li>
        ))}
      </ol>
      <p className="mt-6 flex flex-wrap gap-x-6 gap-y-1 text-sm">
        <span className="flex items-center gap-2">
          <span aria-hidden className="size-3 rounded-xs bg-primary" /> {words.here}
        </span>
        <span className="flex items-center gap-2">
          <span aria-hidden className="size-3 rounded-xs bg-chart-rest" /> {words.model}
        </span>
      </p>
      <p className="mt-6 max-w-2xl text-pretty text-muted-foreground">{words.note}</p>

      <h3 className="mt-20 mb-6 text-xl">{words.parts.title}</h3>
      <dl className="grid border-t">
        {words.parts.items.map(({ label, value }) => (
          <div key={label} className="grid gap-x-6 border-b py-3 sm:grid-cols-[14rem_minmax(0,1fr)]">
            <dt className="font-semibold">{label}</dt>
            <dd className="text-pretty text-muted-foreground">{value}</dd>
          </div>
        ))}
      </dl>
    </Chapter>
  );
}

/** Text with links in it, written like [this](https://example.com). */
function WithLinks({ text }: { text: string }) {
  return text.split(/(\[[^\]]+\]\([^)]+\))/).map((piece) => {
    const [, label, href] = /^\[([^\]]+)\]\(([^)]+)\)$/.exec(piece) ?? [];
    return href ? (
      <a key={piece} href={href} className="underline underline-offset-3 hover:text-foreground">
        {label}
      </a>
    ) : (
      piece
    );
  });
}
