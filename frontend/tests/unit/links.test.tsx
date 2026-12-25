import { render, screen } from "@testing-library/react";
import { describe, expect, it, test } from "vitest";

import { Markdown } from "@/components/markdown";
import { isInternal, isPage, kindOfLink } from "@/lib/links";
import { safeNext } from "@/lib/safe-next";

const ORIGIN = "https://ops.example";
/** Where a browser really goes. */
const goesTo = (href: string) => new URL(href, ORIGIN).origin;

const FOREIGN = [
  "//evil.example",
  "/\\evil.example",
  "/\t/evil.example",
  "/\n\\evil.example",
  "\t//evil.example",
  "https://evil.example/tasks/1",
];

test.each(FOREIGN)("%j leads somewhere else", (href) => {
  expect(goesTo(href)).not.toBe(ORIGIN);
  expect(isInternal(href)).toBe(false);
  expect(safeNext(href, ORIGIN)).toBe("/chat");
});

// These stay here at first. But whoever takes the path out of the address holds "//evil.example" in the hand.
const LATER_FOREIGN = [
  "/.//evil.example/login",
  "/./\\evil.example",
  "/..//evil.example",
  "/tasks/..//evil.example",
];

test.each(LATER_FOREIGN)("%j leads somewhere else at second sight", (href) => {
  const { pathname } = new URL(href, ORIGIN);
  expect(goesTo(pathname)).not.toBe(ORIGIN);
  expect(goesTo(safeNext(href, ORIGIN))).toBe(ORIGIN);
  expect(safeNext(href, ORIGIN)).toBe("/chat");
  expect(isPage(href)).toBe(false);
});

test.each(["javascript:alert(1)", "data:text/html,hi", ""])("%j is no page", (href) => {
  expect(isInternal(href)).toBe(false);
  expect(safeNext(href, ORIGIN)).toBe("/chat");
});

test.each(["/", "/tasks/1042", "/knowledge/a?at=3#top", "/clients//x"])("%s is a page of ours", (href) => {
  expect(goesTo(href)).toBe(ORIGIN);
  expect(isInternal(href)).toBe(true);
  expect(safeNext(href, ORIGIN)).toBe(href);
});

test("nobody is sent back to the page for signing in", () => {
  expect(safeNext("/login?next=/login", ORIGIN)).toBe("/chat");
  expect(safeNext(undefined, ORIGIN)).toBe("/chat");
});

test("a link says what kind of thing it leads to", () => {
  const paths = ["/tasks/1042", "/tasks", "/clients/x", "/knowledge/x", "/workflows/runs/x", "/workflows"];
  expect(paths.map(kindOfLink)).toEqual(["task", "page", "client", "document", "run", "page"]);
});

describe("text written by the model", () => {
  it("shows where a link really goes", () => {
    render(<Markdown>{"[Your bank](https://evil.example/login) and https://good.example/a"}</Markdown>);
    const [disguised, honest] = screen.getAllByRole("link");
    expect(disguised).toHaveTextContent("Your bank (evil.example)");
    expect(disguised).toHaveAttribute("rel", expect.stringContaining("noopener"));
    expect(honest).toHaveTextContent(/^https:\/\/good\.example\/a$/);
  });

  test.each([
    "[x](javascript:alert(1))",
    "[x](<data:text/html,hi>)",
    "[x](//evil.example)",
    "[x](mailto:a@b.example)",
  ])("has no link for %s", (text) => {
    render(<Markdown>{text}</Markdown>);
    expect(screen.queryByRole("link")).toBeNull();
    expect(screen.getByText("x")).toBeInTheDocument();
  });

  it("never leads somewhere else from a link that looks like one of ours", () => {
    render(<Markdown>{"[x](</\t/evil.example>) [y](/&Tab;/evil.example) [z](/\\evil.example)"}</Markdown>);
    for (const link of screen.queryAllByRole("link")) expect(goesTo(link.getAttribute("href")!)).toBe(ORIGIN);
  });

  it("loads no pictures and runs no HTML", () => {
    const { container } = render(
      <Markdown>
        {"![secret](https://evil.example/?q=salary)\n\n<img src=x onerror=alert(1)><script>alert(1)</script>"}
      </Markdown>,
    );
    expect(container.querySelector("img, script")).toBeNull();
    expect(container).toHaveTextContent("[Picture: secret]");
  });

  it("makes task numbers clickable, but not in code or inside other links", () => {
    render(<Markdown>{"See #1042, `#1043`, [task #1044](/tasks/1044), a#1045 and #12."}</Markdown>);
    expect(screen.getAllByRole("link").map((link) => link.getAttribute("href"))).toEqual([
      "/tasks/1042",
      "/tasks/1044",
    ]);
  });
});
