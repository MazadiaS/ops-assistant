import type { KeyboardEvent } from "react";

/** Enter also ends the input of a Chinese or Japanese word. Safari says so only with an old key code. */
export function endsWord({ nativeEvent }: KeyboardEvent): boolean {
  return nativeEvent.isComposing || nativeEvent.keyCode === 229;
}
