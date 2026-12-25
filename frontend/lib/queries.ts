"use client";

import {
  keepPreviousData,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
  type UseMutationOptions,
} from "@tanstack/react-query";

import { api, ApiError, unwrap } from "@/lib/api-client";
import type { paths } from "@/types/api";

/** The filters of a list, exactly as the API knows them. */
export type Filters<Path extends keyof paths> = paths[Path] extends {
  get: { parameters: { query?: infer Q } };
}
  ? NonNullable<Q>
  : never;

/**
 * Whether to show the error in place of everything else. While the server cannot be reached, the last state
 * stays in sight. But what was deleted, or is no longer for this person, disappears.
 */
export function hasFailed({ isError, data, error }: { isError: boolean; data: unknown; error: unknown }) {
  return isError && (data === undefined || (error instanceof ApiError && [403, 404].includes(error.status)));
}

/*
 * The first part of every key says what kind of thing it is. Live messages from the server
 * name the kinds that have changed, see lib/live.ts.
 */

// --- The assistant ------------------------------------------------------------------

export function useStatus() {
  return useQuery({
    queryKey: ["status"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/chat/status", { signal })),
    staleTime: 60_000,
  });
}

export function useConversations(query: Filters<"/api/v1/chat/conversations"> = {}) {
  return useQuery({
    queryKey: ["conversations", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/chat/conversations", { params: { query }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useChangeConversation() {
  return useSaving(
    ({ id, ...body }: { id: string; title?: string; pinned?: boolean }) =>
      unwrap(
        api.PATCH("/api/v1/chat/conversations/{conversation_id}", {
          params: { path: { conversation_id: id } },
          body,
        }),
      ),
    ["conversations", "conversation"],
  );
}

export function useDeleteConversation() {
  const queries = useQueryClient();
  return useSaving(
    (id: string) =>
      unwrap(
        api.DELETE("/api/v1/chat/conversations/{conversation_id}", {
          params: { path: { conversation_id: id } },
        }),
      ),
    ["conversations"],
    { onSuccess: (_, id) => queries.removeQueries({ queryKey: ["conversation", id] }) },
  );
}

export function useRate(conversationId: string) {
  return useSaving(
    ({ messageId, ...body }: { messageId: string; rating: 1 | -1 | null; note?: string }) =>
      unwrap(
        api.PUT("/api/v1/chat/messages/{message_id}/rating", {
          params: { path: { message_id: messageId } },
          body,
        }),
      ),
    [`conversation/${conversationId}`],
  );
}

// --- Work -----------------------------------------------------------------------------

export type TaskFilters = Filters<"/api/v1/tasks">;

export function useTasks(query: TaskFilters, enabled = true) {
  return useQuery({
    queryKey: ["tasks", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/tasks", { params: { query }, signal })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useTask(number: number) {
  return useQuery({
    queryKey: ["task", number],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/tasks/by-number/{number}", { params: { path: { number } }, signal })),
    enabled: Number.isInteger(number),
  });
}

export function useClients(query: Filters<"/api/v1/clients"> = {}, enabled = true) {
  return useQuery({
    queryKey: ["clients", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/clients", { params: { query }, signal })),
    placeholderData: keepPreviousData,
    enabled,
  });
}

export function useClient(id: string) {
  return useQuery({
    queryKey: ["client", id],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/clients/{client_id}", { params: { path: { client_id: id } }, signal })),
    enabled: id !== "",
  });
}

export function useDocuments(query: Filters<"/api/v1/knowledge"> = {}, enabled = true) {
  return useQuery({
    queryKey: ["documents", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/knowledge", { params: { query }, signal })),
    placeholderData: keepPreviousData,
    enabled,
    // The worker reports when a document is ready. Should that message get lost, this still notices.
    refetchInterval: ({ state }) =>
      state.data?.items.some((one) => one.status === "queued" || one.status === "processing") ? 5_000 : false,
  });
}

export function useDocument(id: string) {
  return useQuery({
    queryKey: ["document", id],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/knowledge/{document_id}", { params: { path: { document_id: id } }, signal })),
  });
}

/** The text of a document as it was written, for changing it. */
export function useArticle(id: string) {
  return useQuery({
    queryKey: ["article", id],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/knowledge/{document_id}/text", { params: { path: { document_id: id } }, signal }),
      ),
    // Every change begins with the newest text.
    gcTime: 0,
  });
}

export function useSearchKnowledge(q: string) {
  return useQuery({
    queryKey: ["documents", "search", q],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/knowledge/search", { params: { query: { q } }, signal })),
    placeholderData: keepPreviousData,
    enabled: q.length > 2,
  });
}

export function useWorkflows() {
  return useQuery({
    queryKey: ["workflows"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/workflows", { signal })),
  });
}

export function useRuns(query: Filters<"/api/v1/workflows/runs">) {
  return useQuery({
    queryKey: ["runs", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/workflows/runs", { params: { query }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useWorkflowRun(id: string) {
  return useQuery({
    queryKey: ["run", id],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/workflows/runs/{run_id}", { params: { path: { run_id: id } }, signal })),
    refetchInterval: ({ state }) =>
      state.data?.status === "queued" || state.data?.status === "running" ? 3_000 : false,
  });
}

/** What has happened, the newest first. Older entries come page by page. */
export function useActivity(query: Filters<"/api/v1/activity">, size = 30) {
  return useInfiniteQuery({
    queryKey: ["activity", query, size],
    queryFn: ({ signal, pageParam }) =>
      unwrap(
        api.GET("/api/v1/activity", {
          params: { query: { ...query, limit: size, offset: pageParam } },
          signal,
        }),
      ),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const seen = pages.length * size;
      return last.items.length > 0 && seen < last.total ? seen : undefined;
    },
    // While somebody reads further down, new entries appear at the top and push the others on.
    select: ({ pages }) => ({
      entries: uniqueById(pages.flatMap(({ items }) => items)),
      total: pages[0]!.total,
    }),
    placeholderData: keepPreviousData,
  });
}

const uniqueById = <Entry extends { id: string }>(entries: Entry[]) => [
  ...new Map(entries.map((entry) => [entry.id, entry])).values(),
];

export function useNotifications() {
  return useQuery({
    queryKey: ["notifications"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/notifications", { signal })),
  });
}

export function useColleagues() {
  return useQuery({
    queryKey: ["colleagues"],
    queryFn: ({ signal }) =>
      unwrap(api.GET("/api/v1/colleagues", { params: { query: { limit: 200 } }, signal })),
    staleTime: 5 * 60_000,
  });
}

export function useTeams() {
  return useQuery({
    queryKey: ["teams"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/teams", { signal })),
    staleTime: 5 * 60_000,
  });
}

// --- Changes --------------------------------------------------------------------------

/** A change, and the kinds of things that have to be loaded again after it. "conversation/123" means only that one. */
export function useSaving<Input, Output>(
  save: (input: Input) => Promise<Output>,
  affected: string[],
  options?: Omit<UseMutationOptions<Output, Error, Input>, "mutationFn">,
) {
  const queries = useQueryClient();
  const loadAgain = () => {
    for (const kind of affected) void queries.invalidateQueries({ queryKey: kind.split("/") });
  };
  return useMutation({
    ...options,
    mutationFn: save,
    onSuccess: (...all) => {
      loadAgain();
      return options?.onSuccess?.(...all);
    },
    onError: (...all) => {
      // Somebody else was faster. So what this page shows is old.
      if (all[0] instanceof ApiError && all[0].status === 409) loadAgain();
      return options?.onError?.(...all);
    },
  });
}
