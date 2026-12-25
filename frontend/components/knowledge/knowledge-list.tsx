"use client";

import { PenLineIcon, UploadIcon } from "lucide-react";
import Link from "next/link";
import { useState } from "react";

import { Filter, FilterRow, SearchField } from "@/components/filters";
import { UploadDocuments } from "@/components/knowledge/add-document";
import { WriteArticle } from "@/components/knowledge/article";
import { DocumentStatus, readersOf } from "@/components/knowledge/marks";
import { useT } from "@/components/language";
import { Empty, Loading, Page, PageHeader, Problem, Sheet, SheetHeader } from "@/components/page";
import { Pager } from "@/components/pager";
import { Button } from "@/components/ui/button";
import { Dialog } from "@/components/ui/dialog";
import { Cell, Head, Row, Table } from "@/components/ui/table";
import { excerpt, wordsOf } from "@/lib/excerpt";
import { useFilters } from "@/lib/filters";
import { DOCUMENT_KIND, options } from "@/lib/labels";
import { hasFailed, useDocuments, useSearchKnowledge } from "@/lib/queries";
import { useSession } from "@/lib/session";
import { useTime } from "@/lib/time";
import type { DocumentKind, SearchHit } from "@/types";

const LIMIT = 50;

export function KnowledgeList() {
  const t = useT();
  const { isAtLeast } = useSession();
  const [adding, setAdding] = useState<"upload" | "write" | null>(null);
  const { values, set, offset, goTo, isFiltered } = useFilters(["q", "kind"]);
  const documents = useDocuments({
    q: values.q,
    kind: (values.kind || undefined) as DocumentKind | undefined,
    limit: LIMIT,
    offset,
  });
  const time = useTime();
  const close = () => setAdding(null);
  const isSearching = values.q.length > 2;
  // A question is hardly ever a title. Then its answer comes first.
  const hasTitles = (documents.data?.items.length ?? 0) > 0;
  const passages = isSearching && <Passages question={values.q} />;

  return (
    <Page wide>
      <PageHeader
        title={t("Knowledge")}
        description={t(
          "Runbooks, policies and notes. The assistant looks here before it answers, and says where it found something.",
        )}
        actions={
          isAtLeast("manager") && (
            <>
              <Button variant="outline" onClick={() => setAdding("write")}>
                <PenLineIcon /> {t("Write an article")}
              </Button>
              <Button onClick={() => setAdding("upload")}>
                <UploadIcon /> {t("Upload")}
              </Button>
            </>
          )
        }
      />
      <Dialog open={adding !== null} onOpenChange={(open) => !open && close()}>
        {adding === "upload" && <UploadDocuments onDone={close} />}
        {adding === "write" && <WriteArticle onDone={close} />}
      </Dialog>
      <FilterRow>
        <SearchField
          label={t("Search, or ask a question")}
          value={values.q}
          onChange={(q) => set({ q })}
          className="sm:max-w-md"
        />
        <Filter
          label={t("Kind")}
          any={t("Any kind")}
          value={values.kind}
          onChange={(kind) => set({ kind })}
          options={options(t, DOCUMENT_KIND)}
        />
      </FilterRow>
      {!hasTitles && passages}
      <Sheet>
        {values.q && <SheetHeader title={t("Documents with this in the title")} className="border-b" />}
        {hasFailed(documents) ? (
          <Problem error={documents.error} retry={() => void documents.refetch()} />
        ) : !documents.data ? (
          <Loading rows={6} />
        ) : documents.data.total === 0 ? (
          <Empty
            title={isFiltered ? t("No document fits") : t("Nothing here yet")}
            className={isFiltered ? "py-6" : ""}
          >
            {!isFiltered &&
              (isAtLeast("manager")
                ? t("Upload your runbooks and policies, and the assistant can answer from them.")
                : t("Your managers can add runbooks and policies."))}
          </Empty>
        ) : (
          <>
            <Table>
              <thead className="max-md:sr-only">
                <tr className="border-b">
                  <Head>{t("Document")}</Head>
                  <Head>{t("Kind")}</Head>
                  <Head>{t("document::About")}</Head>
                  <Head>{t("Who can read it")}</Head>
                  <Head>{t("Changed")}</Head>
                  <Head>{t("State")}</Head>
                </tr>
              </thead>
              <tbody>
                {documents.data.items.map((document) => (
                  <Row
                    key={document.id}
                    className="relative hover:bg-secondary/60 max-md:grid max-md:gap-0.5 max-md:px-4 max-md:py-3"
                  >
                    <Cell className="w-full max-w-0 max-md:w-auto max-md:max-w-none max-md:p-0 max-md:first:pl-0">
                      <Link
                        href={`/knowledge/${document.id}`}
                        className="block truncate font-semibold after:absolute after:inset-0"
                      >
                        {document.title}
                      </Link>
                      <span className="text-xs text-muted-foreground md:hidden">
                        {[t(DOCUMENT_KIND[document.kind]), document.client?.name, readersOf(t, document)]
                          .filter(Boolean)
                          .join(" · ")}
                      </span>
                    </Cell>
                    <Cell className="whitespace-nowrap max-md:hidden">{t(DOCUMENT_KIND[document.kind])}</Cell>
                    <Cell className="whitespace-nowrap max-md:hidden">{document.client?.name ?? "—"}</Cell>
                    <Cell className="whitespace-nowrap max-md:hidden">{readersOf(t, document)}</Cell>
                    <Cell className="whitespace-nowrap text-muted-foreground max-md:hidden">
                      {time.ago(document.updated_at)}
                    </Cell>
                    <Cell className={document.status === "ready" ? "max-md:hidden" : "max-md:p-0"}>
                      <DocumentStatus status={document.status} />
                    </Cell>
                  </Row>
                ))}
              </tbody>
            </Table>
            <Pager total={documents.data.total} offset={offset} limit={LIMIT} onChange={goTo} />
          </>
        )}
      </Sheet>
      {hasTitles && passages}
    </Page>
  );
}

/** The first heading of a text is usually its title, which stands beside it already. */
function placeIn({ title, heading }: SearchHit): string | null {
  if (!heading || heading === title) return null;
  return heading.startsWith(`${title} › `) ? heading.slice(title.length + 3) : heading;
}

/** The same search that the assistant uses. */
function Passages({ question }: { question: string }) {
  const t = useT();
  const found = useSearchKnowledge(question);
  const words = wordsOf(question);
  return (
    <Sheet aria-busy={found.isFetching}>
      <SheetHeader
        title={t("Passages")}
        description={t("The assistant would find the same ones.")}
        className="border-b"
      />
      {hasFailed(found) ? (
        <Problem error={found.error} retry={() => void found.refetch()} />
      ) : !found.data ? (
        <Loading rows={4} />
      ) : found.data.length === 0 ? (
        <Empty title={t("No passage fits")} className="py-6" />
      ) : (
        <ol>
          {!found.data.some(({ fits }) => fits) && (
            <li className="border-b px-4 py-3 text-sm">
              {t.rich("<strong>Nothing fits well.</strong> The closest passages are these:", {
                strong: (words) => <strong>{words}</strong>,
              })}
            </li>
          )}
          {found.data.map((hit) => (
            <li key={`${hit.document_id}/${hit.ordinal}`} className="border-b last:border-b-0">
              <Link
                href={`/knowledge/${hit.document_id}?passage=${hit.ordinal}`}
                className="grid gap-1 px-4 py-3 text-sm hover:bg-secondary/60 focus-visible:-outline-offset-2"
              >
                <span className="flex flex-wrap items-baseline gap-x-2">
                  <strong>{hit.title}</strong>
                  <span className="text-xs text-muted-foreground">
                    {[placeIn(hit), hit.page && t("page {page}", { page: hit.page })]
                      .filter(Boolean)
                      .join(" · ")}
                  </span>
                </span>
                <span className="line-clamp-3 max-w-prose text-muted-foreground wrap-anywhere">
                  {excerpt(hit.text, words).map(({ text, isMarked }, index) =>
                    isMarked ? (
                      <mark key={index} className="rounded-xs bg-primary/15 font-semibold text-foreground">
                        {text}
                      </mark>
                    ) : (
                      text
                    ),
                  )}
                </span>
              </Link>
            </li>
          ))}
        </ol>
      )}
    </Sheet>
  );
}
