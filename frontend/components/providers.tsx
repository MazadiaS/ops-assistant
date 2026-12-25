"use client";

import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "framer-motion";
import { ThemeProvider } from "next-themes";
import { useEffect, useRef, useState, type ReactNode } from "react";

import { useLanguage } from "@/components/language";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ApiError, messageOf } from "@/lib/api-client";
import { notify } from "@/lib/notify";

declare module "@tanstack/react-query" {
  interface Register {
    // `quiet`: the component shows the error itself.
    mutationMeta: { quiet?: boolean };
    queryMeta: { quiet?: boolean };
  }
}

function createQueryClient() {
  return new QueryClient({
    queryCache: new QueryCache({
      onError: (error, query) => {
        // The page still shows what it had. Say that it may be out of date.
        if (query.state.data !== undefined && !query.meta?.quiet)
          notify.error(messageOf(error), { id: "refetch" });
      },
    }),
    mutationCache: new MutationCache({
      onError: (error, _variables, _result, mutation) => {
        if (!mutation.meta?.quiet) notify.error(messageOf(error));
      },
    }),
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        // The answer to a wrong request does not change by asking again.
        retry: (count, error) =>
          count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
      },
    },
  });
}

export function Providers({ nonce, children }: { nonce?: string; children: ReactNode }) {
  const [queryClient] = useState(createQueryClient);
  const { language } = useLanguage();
  const before = useRef(language);
  useEffect(() => {
    // What the server says about tasks, runs and errors comes in the language of the request.
    if (before.current !== language) void queryClient.invalidateQueries();
    before.current = language;
  }, [language, queryClient]);
  return (
    <ThemeProvider
      attribute="class"
      defaultTheme="system"
      enableSystem
      disableTransitionOnChange
      nonce={nonce}
    >
      <QueryClientProvider client={queryClient}>
        <MotionConfig reducedMotion="user">
          <TooltipProvider delayDuration={350}>
            {children}
            <Toaster />
          </TooltipProvider>
        </MotionConfig>
      </QueryClientProvider>
    </ThemeProvider>
  );
}
