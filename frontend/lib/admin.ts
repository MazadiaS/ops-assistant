"use client";

import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api, unwrap } from "@/lib/api-client";
import type { Filters } from "@/lib/queries";

/** What only administrators load. */

export function useStats(days: number) {
  return useQuery({
    queryKey: ["stats", days],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/stats", { params: { query: { days } }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useAllConversations(query: Filters<"/api/v1/admin/conversations">) {
  return useQuery({
    queryKey: ["admin-conversations", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/conversations", { params: { query }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useAnyConversation(id: string) {
  return useQuery({
    queryKey: ["admin-conversation", id],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/admin/conversations/{conversation_id}", {
          params: { path: { conversation_id: id } },
          signal,
        }),
      ),
    // Every time somebody opens it, that is written to the audit log. Coming back to the tab is not opening it.
    staleTime: 5 * 60_000,
    refetchOnWindowFocus: false,
  });
}

export function useAssistantVersions() {
  return useQuery({
    queryKey: ["assistant", "versions"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/assistant", { signal })),
  });
}

export function useAssistantVersion(version: number | undefined) {
  return useQuery({
    queryKey: ["assistant", "version", version],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/admin/assistant/{version}", { params: { path: { version: version! } }, signal }),
      ),
    enabled: version !== undefined,
  });
}

export function useConnection() {
  return useQuery({
    queryKey: ["assistant", "connection"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/assistant/connection", { signal })),
  });
}

export function useToolMatrix() {
  return useQuery({
    queryKey: ["tools"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/tools", { signal })),
  });
}

export function usePeople() {
  return useQuery({
    queryKey: ["people"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/people", { signal })),
  });
}

export function useInvitations() {
  return useQuery({
    queryKey: ["invitations"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/invitations", { signal })),
  });
}

export function useSettings() {
  return useQuery({
    queryKey: ["settings"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/settings", { signal })),
  });
}

export function useAuditLog(query: Filters<"/api/v1/admin/audit">) {
  return useQuery({
    queryKey: ["audit", query],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/audit", { params: { query }, signal })),
    placeholderData: keepPreviousData,
  });
}

export function useWorkflowDefinitions() {
  return useQuery({
    queryKey: ["workflows", "all"],
    queryFn: ({ signal }) => unwrap(api.GET("/api/v1/admin/workflows", { signal })),
  });
}

export function useWorkflowDefinition(id: string | null) {
  return useQuery({
    queryKey: ["workflow", id],
    queryFn: ({ signal }) =>
      unwrap(
        api.GET("/api/v1/admin/workflows/{workflow_id}", { params: { path: { workflow_id: id! } }, signal }),
      ),
    enabled: id !== null,
  });
}
