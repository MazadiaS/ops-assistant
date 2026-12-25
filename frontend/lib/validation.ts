import { z } from "zod";

import { spoken, type Plain, type Speak } from "@/lib/speak";

// Otherwise it tries out whether it may generate code. The security policy of the pages forbids that, and
// Firefox reports every attempt as an error.
z.config({ jitless: true });

/** Always imported from here, so that the line above has run before the first form. */
export { z };

/** For the rules of a form: in the language that the page has when somebody breaks them. */
export const says = (text: Plain) => ({ error: () => spoken()(text) });

const atMost = (count: number) => ({
  error: () =>
    spoken()("Please use at most {count} character. | Please use at most {count} characters.", { count }),
});

/** The same limits as in the backend, which has the last word. */
export const newPassword = z
  .string()
  .min(10, says("Please use at least 10 characters."))
  .max(128, atMost(128));

export const PASSWORD_HINT: Plain =
  "At least 10 characters. A few random words are easy to remember and hard to guess.";

export const LONGEST = {
  title: 200,
  description: 10_000,
  comment: 5_000,
  article: 200_000,
  message: 20_000,
  note: 2_000,
  prompt: 30_000,
  voicePrompt: 8_000,
};

/** A field with a limit cuts off silently what somebody pastes. This says so, and nothing is lost. */
export function tooLong(t: Speak, text: string, what: keyof typeof LONGEST): string | undefined {
  const count = text.trim().length - LONGEST[what];
  if (count <= 0) return undefined;
  return t(
    "{count} character too many. At most {most} are possible. | {count} characters too many. At most {most} are possible.",
    { count, most: t.number(LONGEST[what]) },
  );
}

export const NO_ADDRESS: Plain =
  "This does not look like an email address. It should be like ana@company.com.";

export const emailAddress = z
  .string()
  .trim()
  .min(1, says("Please enter an email address."))
  .pipe(z.email(says(NO_ADDRESS)));

/** People write "harbor-dental.com", and that is enough. */
export const website = z
  .string()
  .trim()
  .max(300, says("This is too long."))
  .transform((text) => (text === "" || /^https?:\/\//i.test(text) ? text : `https://${text}`))
  .refine(
    (text) => text === "" || /^https?:\/\/[^\s/.]+(\.[^\s/.]+)+(\/\S*)?$/i.test(text),
    says("This does not look like the address of a website. It should be like company.com."),
  );

/** For the fields of a form: a text that must be there. */
export const required = (message: Plain, longest = 200) =>
  z.string().trim().min(1, says(message)).max(longest, atMost(longest));

/** The same for a text that may be missing. */
export const optional = (longest: number) => z.string().trim().max(longest, atMost(longest));
