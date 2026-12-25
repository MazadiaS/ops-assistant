import { act, fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, expect, test, vi } from "vitest";

import { Replay } from "@/components/landing/replay";
import { TEXTS } from "@/lib/landing/texts";

/** What the sound of this browser does: at which second it is, after so many seconds. */
let position: (seconds: number) => number;
const pause = vi.fn();

beforeEach(() => {
  vi.useFakeTimers();
  pause.mockClear();
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
  vi.stubGlobal(
    "Audio",
    class {
      began = performance.now();
      ended = false;
      play = () => Promise.resolve();
      pause = pause;
      get currentTime() {
        return position((performance.now() - this.began) / 1000);
      }
    },
  );
  return () => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  };
});

const pass = (seconds: number) => act(() => vi.advanceTimersByTime(seconds * 1000));

function listen() {
  render(<Replay words={TEXTS.en.replay} />);
  fireEvent.click(screen.getByRole("button", { name: /Hear it/ }));
}

test("what is shown follows the sound, also when it is slow", () => {
  position = (seconds) => seconds / 2;
  listen();
  pass(8);
  expect(screen.getByText("Hears you")).toBeInTheDocument();
  pass(5);
  expect(screen.getByText("Thinking…")).toBeInTheDocument();
  expect(pause).not.toHaveBeenCalled();
});

test("if the sound gets stuck, the words go on without it", () => {
  position = (seconds) => Math.min(seconds, 2);
  listen();
  pass(4.5);
  expect(screen.getByText("Hears you")).toBeInTheDocument();
  expect(pause).not.toHaveBeenCalled();
  pass(1);
  expect(pause).toHaveBeenCalledOnce();
  // It goes on at second 2, where it had stopped, and the question ends at second 5.56.
  pass(2);
  expect(screen.getByText("Hears you")).toBeInTheDocument();
  pass(3);
  expect(screen.getByText("Thinking…")).toBeInTheDocument();
  pass(25);
  expect(screen.getByText("Waiting for you")).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Hear it/ })).toBeInTheDocument();
});
