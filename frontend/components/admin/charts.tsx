"use client";

import { useId, useState, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";

import { useT } from "@/components/language";
import { Sheet, SheetHeader } from "@/components/page";
import { Button } from "@/components/ui/button";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { useMediaQuery } from "@/lib/hooks";
import { labelledDays, scaleFor } from "@/lib/scale";
import { useTime } from "@/lib/time";
import { cn } from "@/lib/utils";

type Series = { key: string; label: string; color: string };
type Day = { day: string; values: Record<string, number> };

/** Columns, one for each day, and the same numbers as a table. */
export function DayChart({
  title,
  description,
  series,
  days,
  format,
  formatTick = (value) => format(value),
  isWhole,
}: {
  title: string;
  description?: ReactNode;
  /** From the bottom up. */
  series: Series[];
  days: Day[];
  format: (value: number) => string;
  /** All labels of an axis are written alike, so it also gets the distance between two lines. */
  formatTick?: (value: number, step: number) => string;
  /** The values are counts, so there is nothing between 1 and 2. */
  isWhole?: boolean;
}) {
  const t = useT();
  const [isTable, setTable] = useState(false);
  const time = useTime();
  const totalOf = (day: Day) => series.reduce((sum, { key }) => sum + (day.values[key] ?? 0), 0);
  return (
    <Sheet className="flex flex-col">
      <SheetHeader
        title={title}
        description={description}
        actions={
          <Button variant="ghost" size="sm" onClick={() => setTable(!isTable)} className="-mt-1 -mr-1.5">
            {isTable ? t("Show the chart") : t("Show as a table")}
          </Button>
        }
      />
      {series.length > 1 && !isTable && (
        <ul className="flex flex-wrap gap-x-4 gap-y-1 px-4 pb-3 text-xs text-muted-foreground">
          {series.map(({ key, label, color }) => (
            <li key={key} className="flex items-center gap-1.5">
              <span aria-hidden className={cn("size-2.5 rounded-xs", color)} />
              {label}
            </li>
          ))}
        </ul>
      )}
      {isTable ? (
        <div className="max-h-72 overflow-y-auto border-t">
          <Table>
            <thead>
              <tr className="border-b">
                <Head>{t("Day")}</Head>
                {series.map(({ key, label }) => (
                  <Head key={key} className="text-right">
                    {label}
                  </Head>
                ))}
                {series.length > 1 && <Head className="text-right">{t("Together")}</Head>}
              </tr>
            </thead>
            <tbody>
              {days.toReversed().map((day) => (
                <Row key={day.day}>
                  <Cell className="py-1.5">{time.date(day.day)}</Cell>
                  {series.map(({ key }) => (
                    <Cell key={key} className="py-1.5 text-right tabular-nums">
                      {format(day.values[key] ?? 0)}
                    </Cell>
                  ))}
                  {series.length > 1 && (
                    <Cell className="py-1.5 text-right font-semibold tabular-nums">
                      {format(totalOf(day))}
                    </Cell>
                  )}
                </Row>
              ))}
            </tbody>
          </Table>
        </div>
      ) : (
        <Plot
          title={title}
          series={series}
          days={days}
          totalOf={totalOf}
          format={format}
          formatTick={formatTick}
          isWhole={isWhole}
        />
      )}
    </Sheet>
  );
}

const share = (part: number, whole: number) => `${(100 * part) / whole}%`;

function Plot({
  title,
  series,
  days,
  totalOf,
  format,
  formatTick,
  isWhole,
}: {
  title: string;
  series: Series[];
  days: Day[];
  totalOf: (day: Day) => number;
  format: (value: number) => string;
  formatTick: (value: number, step: number) => string;
  isWhole?: boolean;
}) {
  const t = useT();
  const id = useId();
  const time = useTime();
  const isNarrow = useMediaQuery("(max-width: 640px)");
  const [active, setActive] = useState<number | null>(null);
  const { top, ticks } = scaleFor(Math.max(0, ...days.map(totalOf)), isWhole);
  const labels = labelledDays(
    days.map(({ day }) => day),
    isNarrow ? 4 : 7,
  );
  const label = (tick: number) => formatTick(tick, ticks[1] ?? 1);
  const last = days.length - 1;
  const shown = active === null ? null : days[Math.min(active, last)];

  function point(event: PointerEvent<HTMLElement>) {
    const { left, width } = event.currentTarget.getBoundingClientRect();
    setActive(Math.min(last, Math.max(0, Math.floor(((event.clientX - left) / width) * days.length))));
  }

  function move(event: KeyboardEvent) {
    const steps: Record<string, number> = {
      ArrowLeft: (active ?? days.length) - 1,
      ArrowRight: (active ?? last - 1) + 1,
      Home: 0,
      End: last,
    };
    const next = steps[event.key];
    if (next === undefined) return;
    event.preventDefault();
    setActive(Math.min(last, Math.max(0, next)));
  }

  const inWords = (day: Day) =>
    [
      `${time.date(day.day)}: ${format(totalOf(day))}`,
      ...(series.length > 1
        ? series.map(({ key, label }) => `${label} ${format(day.values[key] ?? 0)}`)
        : []),
    ].join(", ");

  return (
    <div className="mt-auto grid grid-cols-[auto_minmax(0,1fr)] gap-x-2 px-4 pt-2 pb-3">
      <div
        aria-hidden
        className="relative h-44 min-w-6 text-right text-xs text-muted-foreground tabular-nums"
      >
        {/* The widest label gives the column its width; the others are placed beside their lines. */}
        <span className="invisible">{ticks.map(label).sort((a, b) => b.length - a.length)[0]}</span>
        {ticks.map((tick) => (
          <span key={tick} style={{ bottom: share(tick, top) }} className="absolute right-0 translate-y-1/2">
            {label(tick)}
          </span>
        ))}
      </div>
      <div
        role="slider"
        tabIndex={0}
        aria-label={t("{title}, day by day", { title })}
        aria-readonly
        aria-valuemin={0}
        aria-valuemax={last}
        aria-valuenow={active ?? last}
        aria-valuetext={inWords(shown ?? days[last]!)}
        aria-describedby={id}
        onKeyDown={move}
        onPointerMove={point}
        onPointerDown={point}
        onPointerLeave={() => setActive(null)}
        onBlur={() => setActive(null)}
        className="relative h-44 touch-pan-y rounded-xs"
      >
        {ticks.map((tick) => (
          <div
            key={tick}
            style={{ bottom: share(tick, top) }}
            className={cn("absolute inset-x-0 h-px translate-y-1/2 bg-border", tick === 0 && "bg-input")}
          />
        ))}
        <div className="absolute inset-0 flex">
          {days.map((day, index) => (
            <Column key={day.day} day={day} series={series} top={top} isActive={index === active} />
          ))}
        </div>
        {shown && active !== null && (
          <Reading
            series={series}
            day={shown}
            total={totalOf(shown)}
            format={format}
            at={(active + 0.5) / days.length}
          />
        )}
      </div>
      <div aria-hidden className="relative col-start-2 mt-1.5 h-4 text-xs text-muted-foreground">
        {labels.map((index) => (
          <span
            key={index}
            style={{ left: share(index + 0.5, days.length) }}
            className="absolute -translate-x-1/2 whitespace-nowrap"
          >
            {time.date(days[index]!.day)}
          </span>
        ))}
      </div>
      <p id={id} className="sr-only">
        {t("Use the arrow keys to go from day to day, or show the numbers as a table.")}
      </p>
    </div>
  );
}

function Column({
  day,
  series,
  top,
  isActive,
}: {
  day: Day;
  series: Series[];
  top: number;
  isActive: boolean;
}) {
  const parts = series
    .map(({ key, color }) => ({ key, color, value: day.values[key] ?? 0 }))
    .filter(({ value }) => value > 0);
  let below = 0;
  return (
    <div className={cn("relative flex flex-1 justify-center", isActive && "bg-secondary")}>
      <div className="relative h-full w-[min(72%,1.5rem)]">
        {parts.map(({ key, color, value }, index) => {
          const isTop = index === parts.length - 1;
          const place = { bottom: share(below, top), height: share(value, top) };
          below += value;
          return (
            <div
              key={key}
              style={place}
              className={cn(
                "absolute inset-x-0 bg-clip-padding",
                color,
                // A gap in the colour of the sheet keeps two parts apart, without making the column higher.
                isTop ? "rounded-t-[4px]" : "border-t-2 border-t-card",
              )}
            />
          );
        })}
      </div>
    </div>
  );
}

function Reading({
  series,
  day,
  total,
  format,
  at,
}: {
  series: Series[];
  day: Day;
  total: number;
  format: (value: number) => string;
  at: number;
}) {
  const time = useTime();
  return (
    <div
      aria-hidden
      style={{ left: `${at * 100}%` }}
      className={cn(
        "pointer-events-none absolute top-0 z-10 grid gap-1 rounded-md border bg-popover px-3 py-2 text-xs whitespace-nowrap shadow-raised",
        at < 0.25 ? "" : at > 0.75 ? "-translate-x-full" : "-translate-x-1/2",
      )}
    >
      <span className="text-muted-foreground">{time.heading(day.day)}</span>
      <strong className="text-sm">{format(total)}</strong>
      {series.length > 1 &&
        series.map(({ key, label, color }) => (
          <span key={key} className="flex items-center gap-2">
            <span className={cn("h-0.5 w-3", color)} />
            <span className="font-semibold tabular-nums">{format(day.values[key] ?? 0)}</span>
            <span className="text-muted-foreground">{label}</span>
          </span>
        ))}
    </div>
  );
}

/** One number, and what it means. */
export function Figure({
  label,
  value,
  children,
}: {
  label: string;
  value: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="grid content-start gap-0.5 bg-card px-4 py-3.5">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="grid gap-1">
        <span className="text-xl font-bold tracking-tight">{value}</span>
        {children && <span className="text-xs text-muted-foreground">{children}</span>}
      </dd>
    </div>
  );
}

export function Figures({ children }: { children: ReactNode }) {
  return (
    <dl className="grid grid-cols-2 gap-px overflow-hidden rounded-lg border bg-border md:grid-cols-3 xl:grid-cols-6">
      {children}
    </dl>
  );
}

/** A number in a table, with a bar that makes the rows comparable at a glance. */
export function Bar({ value, largest, children }: { value: number; largest: number; children: ReactNode }) {
  return (
    <span className="flex items-center gap-2.5">
      <span className="w-9 shrink-0 text-right tabular-nums">{children}</span>
      <span aria-hidden className="h-2.5 min-w-10 flex-1">
        <span
          style={{ width: share(value, largest || 1) }}
          className="block h-full min-w-px rounded-r-[4px] bg-chart-1"
        />
      </span>
    </span>
  );
}
