"use client";

import { BaseStyles } from "@primer/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState, type ReactNode } from "react";

export function Providers({ children }: { children: ReactNode }) {
  const [client] = useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { retry: 1, staleTime: 10000 } },
      }),
  );
  return (
    <QueryClientProvider client={client}>
      <BaseStyles>{children}</BaseStyles>
    </QueryClientProvider>
  );
}
