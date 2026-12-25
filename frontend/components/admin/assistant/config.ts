import type { Plain, Speak } from "@/lib/speak";
import type { AssistantConfig, AssistantConfigInput, Effort } from "@/types";

/** Everything about the assistant that can be changed here. */
export type Form = Required<Omit<AssistantConfigInput, "note" | "basis">>;

export const formOf = (config: AssistantConfig): Form => ({
  system_prompt: config.system_prompt,
  voice_prompt: config.voice_prompt,
  model: config.model,
  effort: config.effort,
  voice_model: config.voice_model,
  voice_effort: config.voice_effort,
  max_steps: config.max_steps,
  max_output_tokens: config.max_output_tokens,
  tool_descriptions: config.tool_descriptions as Record<string, string>,
  suggestions: config.suggestions,
});

/** How thorough the model is. More takes longer, and costs more. */
export const EFFORT: Record<Effort, Plain> = {
  low: "effort::Low",
  medium: "effort::Medium",
  high: "effort::High",
  xhigh: "effort::Very high",
  max: "effort::Highest",
};

export type Change = { label: string; before: string; after: string };

/** What is different between two versions, in words. */
export function changesBetween(
  t: Speak,
  before: Form,
  after: Form,
  titleOf: (tool: string) => string,
): Change[] {
  const model = (name: string | null) => name ?? t("model::Default");
  const effort = (level: Effort) => t(EFFORT[level]);
  const steps = (count: number) => t("{count} step | {count} steps", { count });
  const tokens = (count: number) => t("{count} token | {count} tokens", { count });
  const tools = new Set([...Object.keys(before.tool_descriptions), ...Object.keys(after.tool_descriptions)]);
  const described = (form: Form, tool: string) => form.tool_descriptions[tool] ?? t("Built-in description");
  const pairs: [string, string, string][] = [
    [t("Instructions"), before.system_prompt, after.system_prompt],
    [t("For spoken answers"), before.voice_prompt, after.voice_prompt],
    [t("Model"), model(before.model), model(after.model)],
    [t("Thoroughness"), effort(before.effort), effort(after.effort)],
    [t("Model for talking"), model(before.voice_model), model(after.voice_model)],
    [t("Thoroughness when talking"), effort(before.voice_effort), effort(after.voice_effort)],
    [t("Most steps for one answer"), steps(before.max_steps), steps(after.max_steps)],
    [t("Longest answer"), tokens(before.max_output_tokens), tokens(after.max_output_tokens)],
    [t("Suggestions"), before.suggestions.join("\n"), after.suggestions.join("\n")],
    ...[...tools].map((tool): [string, string, string] => [
      t("Description of “{title}”", { title: titleOf(tool) }),
      described(before, tool),
      described(after, tool),
    ]),
  ];
  return pairs.flatMap(([label, a, b]) => (a === b ? [] : [{ label, before: a, after: b }]));
}
