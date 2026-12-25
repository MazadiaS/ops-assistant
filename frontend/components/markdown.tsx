"use client";

import { ExternalLinkIcon } from "lucide-react";
import { memo, type ComponentProps, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { useT } from "@/components/language";
import { AppLink } from "@/components/link-chip";
import { isInternal, isPage } from "@/lib/links";
import { cn } from "@/lib/utils";

/**
 * Text written by a model. It may repeat what stands in a document or a note of a client, so
 * it is never trusted: no HTML, no pictures (loading one would tell its server something),
 * and links to other sites show where they lead.
 */
export const Markdown = memo(function Markdown({
  children,
  className,
}: {
  children: string;
  className?: string;
}) {
  return (
    // In a table, words may only break where they have to: otherwise its columns would shrink to single letters.
    <div
      dir="auto"
      className={cn("grid gap-3 wrap-anywhere [&_table]:wrap-break-word [&>*]:min-w-0", className)}
    >
      <ReactMarkdown remarkPlugins={PLUGINS} components={COMPONENTS}>
        {children}
      </ReactMarkdown>
    </div>
  );
});

function TextLink({ href = "", children }: ComponentProps<"a">) {
  const t = useT();
  if (isInternal(href)) return isPage(href) ? <AppLink href={href}>{children}</AppLink> : <>{children}</>;
  const host = hostOf(href);
  if (!host) return <>{children}</>;
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer nofollow"
      className="rounded-xs text-primary underline underline-offset-2"
    >
      {children}
      {/* The words of a link can promise anything. This is where it really goes. */}
      {!isJust(children, href) && <span className="text-muted-foreground"> ({host})</span>}
      <ExternalLinkIcon
        aria-label={t("opens in a new tab")}
        className="ml-1 inline size-3.5 align-[-0.1em]"
      />
    </a>
  );
}

function Picture({ alt }: { alt?: string }) {
  const t = useT();
  return alt ? <span className="text-muted-foreground">{t("[Picture: {alt}]", { alt })}</span> : null;
}

function hostOf(href: string): string | null {
  try {
    const url = new URL(href);
    return url.protocol === "https:" || url.protocol === "http:" ? url.host : null;
  } catch {
    return null;
  }
}

function isJust(children: ReactNode, href: string): boolean {
  return children === href || (Array.isArray(children) && children.length === 1 && children[0] === href);
}

// Headings inside an answer must not compete with those of the page.
const heading = ({ children }: { children?: ReactNode }) => <p className="pt-1 font-bold">{children}</p>;

const COMPONENTS: Components = {
  a: TextLink,
  h1: heading,
  h2: heading,
  h3: heading,
  h4: heading,
  h5: heading,
  h6: heading,
  img: Picture,
  ul: ({ children }) => (
    <ul className="grid list-disc gap-1 pl-5 marker:text-muted-foreground">{children}</ul>
  ),
  ol: ({ children, start }) => (
    <ol start={start} className="grid list-decimal gap-1.5 pl-6 marker:text-muted-foreground">
      {children}
    </ol>
  ),
  blockquote: ({ children }) => (
    <blockquote className="grid gap-2 border-l-2 border-input pl-3 text-muted-foreground">
      {children}
    </blockquote>
  ),
  code: ({ children }) => (
    <code className="rounded-sm bg-secondary px-1 py-0.5 font-mono text-[0.9em]">{children}</code>
  ),
  pre: ({ children }) => (
    <pre
      tabIndex={0}
      className="overflow-x-auto rounded-md bg-secondary p-3 font-mono text-[0.82rem] leading-relaxed [&>code]:bg-transparent [&>code]:p-0"
    >
      {children}
    </pre>
  ),
  hr: () => <hr />,
  table: ({ children }) => (
    <div className="overflow-x-auto" tabIndex={0}>
      <table className="w-full border-collapse text-sm">{children}</table>
    </div>
  ),
  tr: ({ children }) => <tr className="border-b last:border-b-0">{children}</tr>,
  th: ({ children }) => (
    <th className="py-1.5 pr-4 text-left text-xs font-semibold text-muted-foreground">{children}</th>
  ),
  td: ({ children }) => <td className="py-1.5 pr-4 align-top">{children}</td>,
};

// --- Task numbers in running text ---------------------------------------------------

type Node = { type: string; value?: string; url?: string; children?: Node[] };

/** Turns #1042 into a link, but not inside code or other links. */
function remarkTasks() {
  const split = (text: string): Node[] =>
    text.split(/(?<![\w&/])(#\d{3,7})\b/).flatMap((piece, index): Node[] => {
      if (!piece) return [];
      const plain = { type: "text", value: piece };
      return index % 2 ? [{ type: "link", url: `/tasks/${piece.slice(1)}`, children: [plain] }] : [plain];
    });
  const walk = (node: Node) => {
    node.children = node.children?.flatMap((child) => {
      if (child.type === "text") return split(child.value ?? "");
      if (child.type !== "link" && child.type !== "linkReference") walk(child);
      return [child];
    });
  };
  return (tree: unknown) => walk(tree as Node);
}

const PLUGINS = [remarkGfm, remarkTasks];
