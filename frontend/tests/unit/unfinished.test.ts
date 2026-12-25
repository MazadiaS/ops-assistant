import { expect, test } from "vitest";

import { tidyEnd } from "@/lib/unfinished";

const ANSWER =
  "I created [#1042](/tasks/1042) for **Harbor Dental**. It is due [tomorrow](/tasks/1042?tab=due), * and 2 * 3 is 6.";

test("a link is only its words until its address is complete", () => {
  expect(tidyEnd("See [#1042](/tas")).toBe("See #1042");
  expect(tidyEnd("See [#1042](")).toBe("See #1042");
  expect(tidyEnd("See [#1042]")).toBe("See #1042");
  expect(tidyEnd("See [#10")).toBe("See #10");
  expect(tidyEnd("See [")).toBe("See ");
  expect(tidyEnd("See [#1042](/tasks/1042)")).toBe("See [#1042](/tasks/1042)");
});

test("something bold is bold from its first letter on", () => {
  expect(tidyEnd("For **Har")).toBe("For **Har**");
  expect(tidyEnd("For **Harbor*")).toBe("For **Harbor**");
  expect(tidyEnd("For **Harbor**")).toBe("For **Harbor**");
  expect(tidyEnd("For **")).toBe("For ");
  expect(tidyEnd("For *")).toBe("For ");
});

test("whatever came before stays as it is", () => {
  expect(tidyEnd("- [x] done\n- [ ] open\n\nAnd **this")).toBe("- [x] done\n- [ ] open\n\nAnd **this**");
  expect(tidyEnd("An odd ** star.\n\nNext")).toBe("An odd ** star.\n\nNext");
  expect(tidyEnd("```\nif a[0")).toBe("```\nif a[0");
  expect(tidyEnd("```\na[0]\n```\n\nThe **first")).toBe("```\na[0]\n```\n\nThe **first**");
});

test("no half sign is ever shown while an answer arrives", () => {
  for (let end = 0; end <= ANSWER.length; end++) {
    const shown = tidyEnd(ANSWER.slice(0, end));
    const withoutLinks = shown.replace(/\[[^[\]]*\]\([^()]*\)/g, "");
    expect(withoutLinks, shown).not.toMatch(/[[\]()]/);
    expect(shown.split("**").length % 2, shown).toBe(1);
  }
  expect(tidyEnd(ANSWER)).toBe(ANSWER);
});
