"use client";

import { Feed } from "@/components/activity/feed";
import { Filter, FilterRow } from "@/components/filters";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet, ShowMore } from "@/components/page";
import { useFilters } from "@/lib/filters";
import { options } from "@/lib/labels";
import { hasFailed, useActivity, useColleagues, useTeams, type Filters } from "@/lib/queries";
import { useSession } from "@/lib/session";
import type { Plain } from "@/lib/speak";

type About = NonNullable<Filters<"/api/v1/activity">["about"]>;

const ABOUT: Record<About, Plain> = {
  notes: "Notes",
  tasks: "Tasks",
  clients: "Clients",
  documents: "Documents",
  workflows: "Workflows",
};

export function ActivityPage() {
  const t = useT();
  const { me } = useSession();
  const { values, set, isFiltered } = useFilters(["about", "person", "team"]);
  const people = useColleagues().data ?? [];
  const teams = useTeams().data ?? [];
  const activity = useActivity(
    {
      about: (values.about || undefined) as About | undefined,
      person_id: values.person || undefined,
      team_id: values.team || undefined,
    },
    50,
  );
  return (
    <Page>
      <PageHeader
        title={t("Activity")}
        description={t("What your colleagues did, by hand or through the assistant.")}
      />
      <FilterRow>
        <Filter
          label={t("filter::What")}
          any={t("Everything")}
          value={values.about}
          onChange={(about) => set({ about })}
          options={options(t, ABOUT)}
        />
        <Filter
          label={t("filter::Who")}
          any={t("Everybody")}
          value={values.person}
          onChange={(person) => set({ person })}
          options={people.map(({ id, full_name }) => ({
            value: id,
            label: id === me.user.id ? t("{name} (you)", { name: full_name }) : full_name,
          }))}
        />
        {teams.length > 1 && (
          <Filter
            label={t("Team")}
            any={t("All teams")}
            value={values.team}
            onChange={(team) => set({ team })}
            options={teams.map(({ id, name }) => ({ value: id, label: name }))}
          />
        )}
      </FilterRow>
      <Sheet className="px-4 py-3.5">
        {hasFailed(activity) ? (
          <Problem error={activity.error} retry={() => void activity.refetch()} />
        ) : !activity.data ? (
          <Loading rows={8} className="p-0" />
        ) : activity.data.entries.length === 0 ? (
          <Empty title={isFiltered ? t("Nothing fits") : t("Nothing has happened yet")} />
        ) : (
          <div className="grid gap-4">
            <Feed entries={activity.data.entries} heading="h2" />
            <ShowMore pages={activity}>{t("Show older entries")}</ShowMore>
          </div>
        )}
      </Sheet>
    </Page>
  );
}
