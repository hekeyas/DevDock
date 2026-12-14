"use client";

import {
  Suspense,
  useCallback,
  useEffect,
  useState,
  useRef,
  type ReactNode,
} from "react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useLibrary } from "@/lib/api/desktop";
import { AgentConsole } from "@/features/AgentConsole";
import { AppHeader } from "./AppHeader";
import { FloatingAgent } from "./FloatingAgent";
import {
  WorkbenchContext,
  useWorkbench,
  usePageSkill,
} from "./WorkbenchContext";
import h from "./AppHeader.module.css";
import s from "./WorkbenchLayout.module.css";

function ChatDeepLink() {
  const params = useSearchParams(),
    { openChat } = useWorkbench();
  useEffect(() => {
    if (params.get("chat") !== "workbench") return;
    openChat();
    const url = new URL(location.href);
    url.searchParams.delete("chat");
    history.replaceState(history.state, "", url);
  }, [params, openChat]);
  return null;
}

export function WorkbenchLayout({ children }: { children: ReactNode }) {
  const path = usePathname();
  const router = useRouter();
  const match = /^\/local\/(-?[1-9]\d*)(?:\/(editor|agent|map))?\/?$/.exec(
    path,
  );
  const repoId =
    match && Number.isSafeInteger(Number(match[1]))
      ? Number(match[1])
      : undefined;
  const repository = useLibrary().data?.items.find((row) => row.id === repoId);
  const launcher = useRef<HTMLButtonElement>(null);
  const [open, setOpen] = useState(false);
  const [focus, setFocus] = useState(false);
  const [projectId, setProjectId] = useState<number>();
  const [role, setRole] = useState<"workbench" | "project">("workbench");
  const sameProject = projectId !== undefined && projectId === repoId;
  const project = role === "project" && sameProject;
  const page = usePageSkill(path);
  const projectSkill = usePageSkill(
    sameProject ? "/local/" + projectId + "/agent" : "",
  );
  const projectPage = {
    ...projectSkill,
    loading: page.loading || projectSkill.loading,
    error: page.error ?? projectSkill.error,
    reload: page.error ? page.reload : projectSkill.reload,
  };
  const openChat = useCallback(() => {
    setRole("workbench");
    setOpen(true);
  }, []);
  const openProject = useCallback(
    (id: number) => {
      setProjectId(id);
      setRole("project");
      setOpen(true);
      if (id !== repoId) router.push("/local/" + id);
    },
    [repoId, router],
  );
  const projectEntry = match?.[2] === "agent";
  useEffect(() => {
    if (projectEntry && repoId !== undefined) openProject(repoId);
  }, [projectEntry, repoId, openProject]);
  return (
    <WorkbenchContext.Provider
      value={{
        focus,
        openChat,
        openProject,
        toggleFocus: () => setFocus((value) => !value),
      }}
    >
      <div className={h.shell}>
        <AppHeader
          launcher={launcher}
          agentOpen={open}
          toggleAgent={() => setOpen((o) => !o)}
        />
        <div className={s.stage} data-focus={focus || undefined}>
          <div className={h.page + " " + s.document} data-document-pane>
            {children}
          </div>
          <FloatingAgent
            open={open}
            project={project}
            repository={repository?.full_name}
            skill={(project ? projectPage : page).skill}
            launcher={launcher}
            onClose={() => setOpen(false)}
            onWorkbench={openChat}
            onProject={
              repoId !== undefined &&
              (project || repository?.status === "ready")
                ? () => openProject(repoId)
                : undefined
            }
          >
            <div className={s.conversation} hidden={project}>
              <AgentConsole page={page} visible={open && !project} />
            </div>
            {sameProject && (
              <div className={s.conversation} hidden={!project}>
                <AgentConsole
                  key={projectId}
                  id={projectId}
                  page={projectPage}
                  visible={open && project}
                />
              </div>
            )}
          </FloatingAgent>
        </div>
      </div>
      <Suspense fallback={null}>
        <ChatDeepLink />
      </Suspense>
    </WorkbenchContext.Provider>
  );
}
