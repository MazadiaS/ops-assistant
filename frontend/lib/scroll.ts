"use client";

import { useCallback, useEffect, useRef, useState, type DependencyList } from "react";

/** Closer than this to the end counts as being there. */
const NEAR = 80;

/**
 * Keeps the newest message in view while an answer is being written, but only for somebody who
 * is at the end already. Whoever has scrolled up to read something is left in peace.
 */
export function useStickToEnd(news: DependencyList) {
  const scroller = useRef<HTMLDivElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const sticks = useRef(true);
  const [isAway, setIsAway] = useState(false);

  const goToEnd = useCallback((behavior: ScrollBehavior = "instant") => {
    sticks.current = true;
    // After the new content has been drawn.
    requestAnimationFrame(() => end.current?.scrollIntoView({ block: "end", behavior }));
  }, []);

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const look = () => {
      const isNear = element.scrollHeight - element.scrollTop - element.clientHeight < NEAR;
      sticks.current = isNear;
      setIsAway(!isNear);
    };
    element.addEventListener("scroll", look, { passive: true });
    return () => element.removeEventListener("scroll", look);
  }, []);

  useEffect(() => {
    if (sticks.current) end.current?.scrollIntoView({ block: "end" });
    // The caller says what counts as news.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, news);

  return { scroller, end, isAway, goToEnd };
}
