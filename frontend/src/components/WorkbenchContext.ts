"use client";
import { createContext, useContext } from "react";
import { useQuery } from "@tanstack/react-query";
import { desktop } from "@/lib/api/desktop";

export interface PageSkill {
  path: string;
  name: string;
  title: string;
  description: string;
  version: string;
  tools: { id: string; label: string; agent: "workbench" | "project" }[];
}
export interface AgentPage {
  path: string;
  skill?: PageSkill;
  loading: boolean;
  error?: string;
  reload: () => void;
}
export function usePageSkill(path: string): AgentPage {
  const query = useQuery({
    queryKey: ["page-skill", path],
    queryFn: ({ signal }) =>
      desktop<PageSkill>(
        "/agents/page-skill?path=" + encodeURIComponent(path),
        { signal },
      ),
    enabled: Boolean(path),
    staleTime: 0,
    retry: false,
    refetchOnMount: "always",
    refetchOnWindowFocus: false,
  });
  return {
    path,
    skill:
      query.data?.path === (path.replace(/\/$/, "") || "/")
        ? query.data
        : undefined,
    loading: query.isFetching || query.isPending,
    error: query.error?.message,
    reload: () => void query.refetch(),
  };
}
interface Workbench {
  focus: boolean;
  toggleFocus: () => void;
  openChat: () => void;
  revealDocument: () => void;
  openProject: (id: number) => void;
}
export const WorkbenchContext = createContext<Workbench | null>(null);
export function useWorkbench() {
  const value = useContext(WorkbenchContext);
  if (!value) throw new Error("WorkbenchLayout is required");
  return value;
}
