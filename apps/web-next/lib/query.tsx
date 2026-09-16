"use client";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

/** Stable keys for lawyer-facing server state (V1-3). */
export const queryKeys = {
  matters: {
    all: ["matters"] as const,
    detail: (id: string) => ["matters", id] as const,
    files: (id: string) => ["matters", id, "files"] as const,
    runs: (id: string) => ["matters", id, "runs"] as const,
    reviewTables: (matterId: string) => ["matters", matterId, "review-tables"] as const,
  },
  libraries: {
    collections: ["libraries", "collections"] as const,
    items: ["libraries", "items"] as const,
    files: (key: string) => ["libraries", "collections", key, "files"] as const,
    item: (id: string) => ["libraries", "items", id] as const,
  },
  reviewTables: {
    detail: (id: string) => ["review-tables", id] as const,
  },
  skills: {
    all: ["skills"] as const,
  },
  conversations: {
    all: ["conversations"] as const,
    messages: (id: string) => ["conversations", id, "messages"] as const,
  },
  workflows: {
    all: ["workflows"] as const,
    detail: (id: string) => ["workflows", id] as const,
  },
  auth: {
    me: ["auth", "me"] as const,
  },
  models: {
    assistant: ["models", "assistant"] as const,
  },
  adminDebug: {
    runs: (failed: boolean) => ["admin", "debug", "runs", failed] as const,
    run: (source: string, id: string) => ["admin", "debug", "run", source, id] as const,
    functions: ["admin", "debug", "functions"] as const,
  },
};

function makeQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 30_000,
        refetchOnWindowFocus: true,
        retry: 1,
      },
    },
  });
}

export function DonnaQueryProvider({ children }: { children: ReactNode }) {
  const [client] = useState(makeQueryClient);
  return <QueryClientProvider client={client}>{children}</QueryClientProvider>;
}
