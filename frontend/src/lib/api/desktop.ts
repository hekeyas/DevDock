import { useEffect } from "react";
import {
  useQuery,
  useMutation,
  useQueryClient,
  type QueryClient,
} from "@tanstack/react-query";
import { api } from "./client";

export interface GitHubRepo {
  id: number;
  full_name: string;
  description: string | null;
  visibility: string;
  language: string | null;
  default_branch: string;
  pushed_at: string | null;
}

export interface Checkout {
  id: number;
  full_name: string;
  visibility: string;
  directory: string;
  status: "queued" | "cloning" | "ready" | "failed";
  message: string;
  percent: number | null;
}

export interface Library {
  root: string;
  items: Checkout[];
}

export interface Account {
  login: string | null;
  disconnected?: boolean;
}

export interface LoginFlow {
  phase: "idle" | "waiting" | "complete" | "failed";
  code: string | null;
  url: string;
  message: string | null;
}

export interface FileChanges {
  changes: { code: string; path: string }[];
  change_count: number;
}
export interface BranchRef {
  ref: string;
  name: string;
  sha: string;
  remote: boolean;
}
export interface Commit {
  sha: string;
  parents: string[];
  subject: string;
  author: string;
  date: string;
}
export interface GitState extends FileChanges {
  branch: string;
  detached: boolean;
  head_sha: string | null;
  branches: BranchRef[];
  commits: Commit[];
  more_commits: boolean;
}

export function desktop<T>(path: string, init?: RequestInit) {
  return api<T>("/desktop" + path, {
    ...init,
    headers: { "X-DevDock-Client": "desktop", ...init?.headers },
  });
}

export function sendDesktop<T>(
  path: string,
  data: unknown,
  method = "POST",
  runId?: string,
) {
  return desktop<T>(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      ...(runId ? { "X-DevDock-Run": runId } : {}),
    },
    body: JSON.stringify(data),
  });
}

export type CreatedRepo = GitHubRepo & { readme_error?: string };

export function createRepository(draft: {
  owner: string;
  name: string;
  description: string;
  visibility: "private" | "public";
  auto_init: boolean;
  readme?: string;
}) {
  return sendDesktop<CreatedRepo>("/repositories", draft);
}

export function useFileChanges(
  id: number,
  enabled = true,
  initial?: FileChanges,
) {
  return useQuery({
    queryKey: ["changes", id],
    queryFn: ({ signal }) =>
      desktop<FileChanges>("/checkouts/" + id + "/changes", { signal }),
    enabled,
    placeholderData: initial,
    refetchOnMount: "always",
    refetchOnWindowFocus: "always",
    refetchInterval: enabled ? 3500 : false,
    retry: false,
  });
}

export function enqueue(id: number, root: string) {
  return desktop<Checkout>("/checkouts", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ github_id: id, root }),
  });
}

export function saveCloneRoot(root: string) {
  return desktop<{ root: string }>("/settings/clone-root", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ root }),
  });
}

export function pickDirectory(directory: string, signal: AbortSignal) {
  return desktop<{ directory: string | null }>("/directories/pick", {
    method: "POST",
    signal,
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ directory }),
  });
}

export function working(item: Checkout) {
  return item.status === "queued" || item.status === "cloning";
}

export function useAccount() {
  return useQuery({
    queryKey: ["github-account"],
    queryFn: ({ signal }) => desktop<Account>("/account", { signal }),
    staleTime: 60_000,
    refetchOnWindowFocus: "always",
    retry: false,
  });
}

const sessionChannel = "devdock-github-session";
async function clearGitHubSession(client: QueryClient) {
  await client.cancelQueries({ queryKey: ["github-account"] });
  client.setQueryData<Account>(["github-account"], {
    login: null,
    disconnected: true,
  });
  client.removeQueries({ queryKey: ["github-repositories"] });
  client.removeQueries({ queryKey: ["github-device-login"] });
}

export function useGitHubSessionSync() {
  const client = useQueryClient();
  useEffect(() => {
    if (!("BroadcastChannel" in window)) return;
    const channel = new BroadcastChannel(sessionChannel);
    channel.onmessage = (event) => {
      if (event.data === "logout")
        void clearGitHubSession(client).then(() =>
          client.invalidateQueries({ queryKey: ["github-account"] }),
        );
    };
    return () => channel.close();
  }, [client]);
}

export function useGitHubLogout() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: () => desktop<Account>("/auth/logout", { method: "POST" }),
    onSuccess: async () => {
      await clearGitHubSession(client);
      if ("BroadcastChannel" in window) {
        const channel = new BroadcastChannel(sessionChannel);
        channel.postMessage("logout");
        channel.close();
      }
    },
  });
}

export function useLibrary() {
  return useQuery({
    queryKey: ["checkouts"],
    queryFn: () => desktop<Library>("/checkouts"),
    refetchInterval: (q) => (q.state.data?.items.some(working) ? 1200 : false),
  });
}

export function visibility(value: string) {
  return (
    {
      public: "公开",
      private: "私有",
      internal: "组织内部",
      local: "本机导入",
    }[value] ?? value
  );
}

export function dateLabel(value: string) {
  return new Date(value).toLocaleDateString("zh-CN", {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}
