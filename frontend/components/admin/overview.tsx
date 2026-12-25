"use client";

import Link from "next/link";
import type { ReactNode } from "react";

import { Bar, DayChart, Figure, Figures } from "@/components/admin/charts";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { PersonName } from "@/components/person";
import { Segments } from "@/components/ui/segments";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useStats } from "@/lib/admin";
import { useFilters } from "@/lib/filters";
import { hasFailed } from "@/lib/queries";
import type { Plain, Speak } from "@/lib/speak";
import { cn } from "@/lib/utils";
import type { Stats } from "@/types";

const RANGES = [7, 30, 90];

export function Overview() {
  const t = useT();
  const { values, set } = useFilters(["days"]);
  const range = RANGES.find((days) => String(days) === values.days) ?? 30;
  const stats = useStats(range);
  return (
    <Page wide>
      <PageHeader
        title={t("Overview")}
        description={t("How much the assistant is used, how well it works and what it costs.")}
        actions={
          <Segments
            label={t("Time")}
            value={String(range)}
            onChange={(days) => set({ days: days === "30" ? "" : days })}
            options={RANGES.map((days) => ({
              value: String(days),
              label: t("{count} day | {count} days", { count: days }),
            }))}
          />
        }
      />
      {hasFailed(stats) ? (
        <Problem error={stats.error} retry={() => void stats.refetch()} />
      ) : !stats.data ? (
        <Loading rows={8} />
      ) : (
        <div className={cn("grid gap-5 transition-opacity", stats.isPlaceholderData && "opacity-60")}>
          <Numbers stats={stats.data} />
        </div>
      )}
    </Page>
  );
}

function Numbers({ stats }: { stats: Stats }) {
  const t = useT();
  const { totals, before, latency } = stats;
  const days = stats.days.length;
  if (totals.questions === 0 && totals.model_calls === 0)
    return (
      <Sheet>
        <Empty
          title={t(
            "Nobody has asked anything in the last {count} day | Nobody has asked anything in the last {count} days",
            { count: days },
          )}
        >
          {t(
            "As soon as your colleagues use the assistant, you see here how much, how well and at what cost.",
          )}
        </Empty>
      </Sheet>
    );
  const rated = totals.good_ratings + totals.bad_ratings;
  return (
    <>
      <Figures>
        <Figure label={t("Questions")} value={t.number(totals.questions)}>
          {change(t, totals.questions, before.questions, days)}
        </Figure>
        <Figure label={t("People who asked")} value={t.number(totals.people)}>
          {before.people > 0 &&
            t("{number} in the {count} day before | {number} in the {count} days before", {
              number: t.number(before.people),
              count: days,
            })}
        </Figure>
        <Figure label={t("Cost")} value={t.money(totals.cost_micros)}>
          {totals.questions > 0 &&
            t("{money} for a question", { money: t.money(totals.cost_micros / totals.questions) })}
        </Figure>
        <Figure
          label={t("First word after")}
          value={latency.first_text_median === null ? "—" : t.took(latency.first_text_median)}
        >
          {latency.first_text_p95 !== null &&
            t("1 in 20 waits longer than {time}", { time: t.took(latency.first_text_p95) })}
        </Figure>
        <Figure
          label={t("Spoken answer after")}
          value={latency.voice_median === null ? "—" : t.took(latency.voice_median)}
        >
          {latency.voice_p95 !== null &&
            t("1 in 20 waits longer than {time}", { time: t.took(latency.voice_p95) })}
        </Figure>
        <Figure label={t("Rated as helpful")} value={rated ? t.percent(totals.good_ratings / rated) : "—"}>
          {rated
            ? t("{count} answer rated | {count} answers rated", { count: rated })
            : t("Nobody has rated an answer")}
        </Figure>
      </Figures>

      <Budget stats={stats} />
      <Attention stats={stats} />

      <div className="grid gap-5 lg:grid-cols-2">
        <DayChart
          title={t("Questions a day")}
          series={[{ key: "questions", label: t("Questions"), color: "bg-chart-1" }]}
          days={stats.days.map(({ day, questions }) => ({ day, values: { questions } }))}
          format={(value) => t("{count} question | {count} questions", { count: value })}
          formatTick={(value) => t.number(value)}
          isWhole
        />
        <DayChart
          title={t("Cost a day")}
          series={[
            { key: "chat", label: t("cost::Written"), color: "bg-chart-1" },
            { key: "voice", label: t("cost::Spoken"), color: "bg-chart-2" },
            { key: "other", label: t("Everything else"), color: "bg-chart-rest" },
          ]}
          days={stats.days.map((day) => ({
            day: day.day,
            values: {
              chat: day.chat_cost_micros,
              voice: day.voice_cost_micros,
              other: day.other_cost_micros,
            },
          }))}
          format={t.money}
          formatTick={(micros, step) => tickMoney(t, micros, step)}
        />
      </div>

      <Tools stats={stats} />
      <div className="grid items-start gap-5 lg:grid-cols-2">
        <People stats={stats} />
        <Versions stats={stats} />
      </div>
      <Models stats={stats} />
    </>
  );
}

/** As many digits as the distance between the lines needs: "$0.05" and "$0.10", or "$5" and "$10". */
function tickMoney(t: Speak, micros: number, step: number): string {
  const fits = (digits: number) =>
    Math.abs((step / 1e6) * 10 ** digits - Math.round((step / 1e6) * 10 ** digits)) < 1e-6;
  return t.money(micros, [0, 2, 3].find(fits) ?? 4);
}

function change(t: Speak, now: number, before: number, count: number): string {
  if (!before)
    return now ? t("None in the {count} day before | None in the {count} days before", { count }) : "";
  const difference = (now - before) / before;
  if (Math.abs(difference) < 0.005)
    return t("As many as in the {count} day before | As many as in the {count} days before", { count });
  // "1,200% more" says less than the two numbers.
  if (difference > 2)
    return t("{number} in the {count} day before | {number} in the {count} days before", {
      number: t.number(before),
      count,
    });
  const percent = t.percent(Math.abs(difference));
  return difference > 0
    ? t("{percent} more than in the {count} day before | {percent} more than in the {count} days before", {
        percent,
        count,
      })
    : t("{percent} fewer than in the {count} day before | {percent} fewer than in the {count} days before", {
        percent,
        count,
      });
}

function Budget({ stats: { budget, totals } }: { stats: Stats }) {
  const t = useT();
  const spent = budget.spent_this_month_micros / 1_000_000;
  const limit = budget.monthly_budget;
  if (!limit) return totals.has_unknown_prices ? <UnknownPrices /> : null;
  const share = spent / limit;
  return (
    <Sheet className="grid gap-2 px-4 py-3.5">
      <div className="flex flex-wrap items-baseline justify-between gap-x-4 text-sm">
        <h2 className="text-sm">{t("Budget of this month")}</h2>
        <p>
          {t.rich("<strong>{spent}</strong> of {limit} used ({percent})", {
            strong: (words) => <strong>{words}</strong>,
            spent: t.money(budget.spent_this_month_micros),
            limit: t.dollars(limit),
            percent: t.percent(share),
          })}
        </p>
      </div>
      <div aria-hidden className="h-2 overflow-hidden rounded-full bg-chart-1/20">
        <div
          style={{ width: `${Math.min(100, share * 100)}%` }}
          className={cn("h-full rounded-full bg-chart-1", share >= 0.9 && "bg-destructive")}
        />
      </div>
      {share >= 1 && (
        <p className="text-sm text-destructive">
          {t.rich(
            "It is used up, so the assistant does not answer until next month. <link>Change the budget</link>",
            {
              link: (words) => (
                <Link href="/admin/settings" className="font-semibold underline underline-offset-3">
                  {words}
                </Link>
              ),
            },
          )}
        </p>
      )}
      {totals.has_unknown_prices && <UnknownPrices />}
    </Sheet>
  );
}

const UnknownPrices = () => {
  const t = useT();
  return (
    <p className="text-sm text-muted-foreground">
      {t("For some of the models no price is known, so the real cost is higher than what you see here.")}
    </p>
  );
};

/** What an administrator should look at. Nothing is shown when there is nothing. */
function Attention({ stats: { totals, tools, days } }: { stats: Stats }) {
  const t = useT();
  const denied = tools.reduce((sum, tool) => sum + tool.denied, 0);
  // The lists begin with the same days, or they would not have what the number promises.
  const period = `days=${days.length}`;
  const points: [number, string, ReactNode][] = [
    [
      totals.bad_ratings,
      t("{count} answer did not help | {count} answers did not help", { count: totals.bad_ratings }),
      <Go key="ratings" href={`/admin/conversations?rated=bad&${period}`}>
        {t("Read them")}
      </Go>,
    ],
    [
      totals.failed_tool_calls,
      t("{count} action of the assistant did not work | {count} actions of the assistant did not work", {
        count: totals.failed_tool_calls,
      }),
      <Go key="failed" href={`/admin/audit?what=tool.failed&${period}`}>
        {t("See which")}
      </Go>,
    ],
    [
      totals.failed_model_calls,
      t(
        "{count} call to a model or a speech service failed | {count} calls to a model or a speech service failed",
        { count: totals.failed_model_calls },
      ),
      null,
    ],
    [
      denied,
      t(
        "{count} action was refused because of a missing permission | {count} actions were refused because of a missing permission",
        { count: denied },
      ),
      <Go key="denied" href={`/admin/audit?what=tool.denied&${period}`}>
        {t("See which")}
      </Go>,
    ],
  ];
  const open = points.filter(([count]) => count > 0);
  if (!open.length) return null;
  return (
    <Sheet>
      <SheetHeader title={t("Worth a look")} />
      <ul className="grid gap-1.5 px-4 pb-4 text-sm">
        {open.map(([, text, link]) => (
          <li key={text}>
            {text}. {link}
          </li>
        ))}
      </ul>
    </Sheet>
  );
}

const Go = ({ href, children }: { href: string; children: ReactNode }) => (
  <Link href={href} className="rounded-xs font-semibold text-primary underline-offset-3 hover:underline">
    {children}
  </Link>
);

function Tools({ stats: { tools } }: { stats: Stats }) {
  const t = useT();
  if (!tools.length) return null;
  const largest = Math.max(...tools.map(({ calls }) => calls));
  return (
    <Sheet>
      <SheetHeader
        title={t("What the assistant did")}
        description={t("Every action, with its outcome.")}
        className="border-b"
      />
      <Table>
        <thead>
          <tr className="border-b">
            <Head>{t("Action")}</Head>
            <Head className="w-[34%]">{t("How often")}</Head>
            <Head className="text-right">{t("Approved")}</Head>
            <Head className="text-right">{t("Declined")}</Head>
            <Head className="text-right">{t("Failed")}</Head>
            <Head className="text-right">{t("Takes")}</Head>
          </tr>
        </thead>
        <tbody>
          {tools.map((tool) => (
            <Row key={tool.name}>
              <Cell className="py-2 font-semibold whitespace-nowrap">{tool.title}</Cell>
              <Cell className="min-w-32 py-2">
                <Bar value={tool.calls} largest={largest}>
                  {t.number(tool.calls)}
                </Bar>
              </Cell>
              <Cell className="py-2 text-right tabular-nums">{tool.approved || "—"}</Cell>
              <Cell className="py-2 text-right tabular-nums">{tool.declined || "—"}</Cell>
              <Cell
                className={cn(
                  "py-2 text-right tabular-nums",
                  tool.failed && "font-semibold text-destructive",
                )}
              >
                {tool.failed || "—"}
              </Cell>
              <Cell className="py-2 text-right whitespace-nowrap tabular-nums">
                {tool.duration_median === null ? "—" : t.took(tool.duration_median)}
              </Cell>
            </Row>
          ))}
        </tbody>
      </Table>
    </Sheet>
  );
}

function People({ stats: { people, days } }: { stats: Stats }) {
  const t = useT();
  if (!people.length) return null;
  const largest = Math.max(...people.map(({ questions }) => questions));
  return (
    <Sheet>
      <SheetHeader title={t("Who asked")} className="border-b" />
      <Table>
        <thead>
          <tr className="border-b">
            <Head>{t("Person")}</Head>
            <Head className="w-[42%]">{t("Questions")}</Head>
            <Head className="text-right">{t("Cost")}</Head>
          </tr>
        </thead>
        <tbody>
          {people.map(({ user, questions, cost_micros }) => (
            <Row key={user.id}>
              <Cell className="max-w-40 py-2">
                <Link
                  href={`/admin/conversations?person=${user.id}&days=${days.length}`}
                  className="block rounded-xs hover:underline"
                >
                  <PersonName person={user} />
                </Link>
              </Cell>
              <Cell className="py-2">
                <Bar value={questions} largest={largest}>
                  {t.number(questions)}
                </Bar>
              </Cell>
              <Cell className="py-2 text-right tabular-nums">{t.money(cost_micros)}</Cell>
            </Row>
          ))}
        </tbody>
      </Table>
    </Sheet>
  );
}

function Versions({ stats: { versions } }: { stats: Stats }) {
  const t = useT();
  if (!versions.length) return null;
  return (
    <Sheet>
      <SheetHeader
        title={t("Versions of the assistant")}
        description={t("So you can see whether a change made it better.")}
        className="border-b"
      />
      <Table>
        <thead>
          <tr className="border-b">
            <Head>{t("Version")}</Head>
            <Head className="text-right">{t("Answers")}</Head>
            <Head className="text-right">{t("answers::Helpful")}</Head>
            <Head className="text-right">{t("answers::Not")}</Head>
            <Head className="text-right">{t("Cost each")}</Head>
          </tr>
        </thead>
        <tbody>
          {versions.map((one) => (
            <Row key={one.version}>
              <Cell className="py-2 font-semibold">
                {one.version === 0 ? t("version::Built in") : t("Version {number}", { number: one.version })}
              </Cell>
              <Cell className="py-2 text-right tabular-nums">{t.number(one.answers)}</Cell>
              <Cell className="py-2 text-right tabular-nums">{one.good_ratings || "—"}</Cell>
              <Cell className="py-2 text-right tabular-nums">{one.bad_ratings || "—"}</Cell>
              <Cell className="py-2 text-right tabular-nums">
                {one.answers ? t.money(one.cost_micros / one.answers) : "—"}
              </Cell>
            </Row>
          ))}
        </tbody>
      </Table>
    </Sheet>
  );
}

const KINDS: Record<string, Plain> = {
  llm: "model::Thinks and writes",
  stt: "model::Listens",
  tts: "model::Speaks",
  embedding: "model::Searches",
};

function Models({ stats: { models } }: { stats: Stats }) {
  const t = useT();
  if (!models.length) return null;
  const amount = (one: Stats["models"][number]) => {
    if (one.kind === "stt") return t("{time} of speech", { time: t.took(one.audio_ms) });
    if (one.kind === "tts") return t("{number} characters", { number: t.compact(one.characters) });
    return t("{read} tokens read, {written} written", {
      read: t.compact(one.input_tokens),
      written: t.compact(one.output_tokens),
    });
  };
  return (
    <Sheet>
      <SheetHeader title={t("Models and services")} className="border-b" />
      <Table>
        <thead>
          <tr className="border-b">
            <Head>{t("Model")}</Head>
            <Head>{t("What for")}</Head>
            <Head className="text-right">{t("Calls")}</Head>
            <Head className="text-right">{t("Failed")}</Head>
            <Head>{t("Amount")}</Head>
            <Head className="text-right">{t("Cost")}</Head>
          </tr>
        </thead>
        <tbody>
          {models.map((one) => (
            <Row key={`${one.kind}/${one.provider}/${one.model}`}>
              <Cell className="py-2 whitespace-nowrap">
                <span className="font-semibold">{one.model}</span>{" "}
                <span className="text-muted-foreground">{one.provider}</span>
              </Cell>
              <Cell className="py-2 whitespace-nowrap">
                {one.kind in KINDS ? t(KINDS[one.kind]!) : one.kind}
              </Cell>
              <Cell className="py-2 text-right tabular-nums">{t.number(one.calls)}</Cell>
              <Cell className="py-2 text-right tabular-nums">{one.failed || "—"}</Cell>
              <Cell className="py-2 whitespace-nowrap text-muted-foreground">{amount(one)}</Cell>
              <Cell className="py-2 text-right whitespace-nowrap tabular-nums">
                {one.priced ? t.money(one.cost_micros) : t("price::Not known")}
              </Cell>
            </Row>
          ))}
        </tbody>
      </Table>
    </Sheet>
  );
}
