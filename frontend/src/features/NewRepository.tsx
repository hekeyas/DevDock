"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import {
  CheckCircleIcon,
  DownloadIcon,
  LinkExternalIcon,
  LockIcon,
  RepoIcon,
  SyncIcon,
} from "@primer/octicons-react";
import { LoadingState } from "@/components/LoadingState";
import {
  createRepository,
  useAccount,
  useLibrary,
  visibility,
  type Account,
  type GitHubRepo,
  type CreatedRepo,
  sendDesktop,
} from "@/lib/api/desktop";
import { CloneLocationDialog } from "./CloneLocationDialog";
import { DockFrame, Problem } from "./DockFrame";
import { GitHubLogin } from "./GitHubLogin";
import { RepositoryAgent, type RepositoryDraft } from "./RepositoryAgent";
import { ReadmeEditor } from "./ReadmeEditor";
import s from "./Dock.module.css";
import f from "./NewRepository.module.css";

function CreatedRepository({
  repo,
  onNew,
  readme,
}: {
  repo: CreatedRepo;
  readme?: string;
  onNew: () => void;
}) {
  const library = useLibrary();
  const router = useRouter();
  const [cloning, setCloning] = useState(false);
  const saveReadme = useMutation({
    mutationFn: () =>
      sendDesktop(
        "/repositories/" + repo.id + "/readme",
        { content: readme },
        "PUT",
      ),
    retry: false,
  });
  return (
    <section className={f.success}>
      <div role="status">
        <h2>
          <CheckCircleIcon size={22} />
          仓库已创建
        </h2>
      </div>
      {repo.readme_error && !saveReadme.isSuccess && (
        <div className={s.problem} role="alert">
          {saveReadme.error?.message || repo.readme_error}
          <button
            type="button"
            className={s.button}
            disabled={saveReadme.isPending}
            onClick={() => saveReadme.mutate()}
          >
            {saveReadme.isPending ? "正在写入…" : "重试写入 README"}
          </button>
        </div>
      )}
      {saveReadme.isSuccess && <div role="status">README 已写入。</div>}
      <div className={f.resultName}>
        <a
          href={"https://github.com/" + repo.full_name}
          target="_blank"
          rel="noreferrer"
        >
          {repo.full_name} <LinkExternalIcon size={14} />
        </a>
        <span className={s.badge}>{visibility(repo.visibility)}</span>
      </div>
      <div className={s.actions}>
        <button
          type="button"
          className={s.primary}
          disabled={!library.data?.root}
          onClick={() => setCloning(true)}
        >
          <DownloadIcon size={15} /> 克隆到本地
        </button>
        <Link className={s.button} href="/">
          查看仓库列表
        </Link>
        <button type="button" className={s.linkButton} onClick={onNew}>
          继续新建
        </button>
      </div>
      {library.isPending && <LoadingState label="正在读取克隆目录…" />}
      {library.error && (
        <Problem
          message={library.error.message}
          retry={() => void library.refetch()}
        />
      )}
      {cloning && library.data && (
        <CloneLocationDialog
          defaultRoot={library.data.root}
          repo={repo}
          onClose={() => setCloning(false)}
          onCloned={(row) => router.push("/local/" + row.id)}
        />
      )}
    </section>
  );
}

type Prefill = { name: string; description: string; public: boolean };
function RepositoryForm({
  owner,
  prefill,
}: {
  owner: string;
  prefill: Prefill;
}) {
  const client = useQueryClient();
  const submitting = useRef(false);
  const [name, setName] = useState(prefill.name);
  const [description, setDescription] = useState(prefill.description);
  const [isPublic, setIsPublic] = useState(prefill.public);
  const [includeReadme, setIncludeReadme] = useState(false);
  const [readme, setReadme] = useState<string | null>(null);
  const [previewRequest, setPreviewRequest] = useState(0);
  useEffect(() => {
    const apply = (event: Event) => {
      const { kind, draft } = (
        event as CustomEvent<{ kind: string; draft?: RepositoryDraft }>
      ).detail;
      if (kind === "draft_repo" && draft) {
        setName(draft.name);
        setDescription(draft.description);
        setReadme(draft.readme);
        setIncludeReadme(true);
      } else if (kind === "preview_readme") {
        setIncludeReadme(true);
        setPreviewRequest((n) => n + 1);
      } else return;
      event.preventDefault();
    };
    window.addEventListener("devdock-repository-form", apply);
    return () => window.removeEventListener("devdock-repository-form", apply);
  }, []);
  const markdown =
    readme ??
    "# " +
      (name.trim() || "项目名称") +
      "\n" +
      (description ? "\n" + description + "\n" : "");
  const create = useMutation({
    mutationFn: createRepository,
    retry: false,
    onSuccess: async (repo) => {
      const key = ["github-repositories", owner];
      await client.cancelQueries({ queryKey: key });
      if (client.getQueryData<Account>(["github-account"])?.login !== owner)
        return;
      client.setQueryData<GitHubRepo[]>(key, (old) =>
        old ? [repo, ...old.filter((item) => item.id !== repo.id)] : undefined,
      );
      void client.invalidateQueries({ queryKey: key });
    },
    onSettled: () => {
      submitting.current = false;
    },
  });
  if (create.data)
    return (
      <CreatedRepository
        repo={create.data}
        readme={create.variables?.readme}
        onNew={() => {
          setName("");
          setDescription("");
          setIsPublic(false);
          setIncludeReadme(false);
          setReadme(null);
          create.reset();
        }}
      />
    );

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    submitting.current = true;
    const data = new FormData(event.currentTarget);
    create.mutate({
      owner,
      name: String(data.get("name") ?? "").trim(),
      description: String(data.get("description") ?? ""),
      visibility: data.get("visibility") === "public" ? "public" : "private",
      auto_init: includeReadme,
      readme: includeReadme ? markdown : undefined,
    });
  }
  return (
    <form
      className={f.form}
      aria-label="新建 GitHub 仓库"
      aria-busy={create.isPending}
      onSubmit={submit}
      onChange={() => {
        if (create.isError) create.reset();
      }}
    >
      <fieldset className={f.fields} disabled={create.isPending}>
        <RepositoryAgent
          name={name}
          description={description}
          onApply={(draft) => {
            setName(draft.name);
            setDescription(draft.description);
            setReadme(draft.readme);
            setIncludeReadme(true);
          }}
        />
        <div className={f.field}>
          <label htmlFor="repo-name">仓库名称</label>
          <div className={f.nameLine}>
            <span className={f.owner} title={owner}>
              {owner}
            </span>
            <span aria-hidden="true" className={f.slash}>
              /
            </span>
            <input
              id="repo-name"
              name="name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              type="text"
              required
              maxLength={100}
              spellCheck={false}
              autoComplete="off"
              aria-describedby="name-help"
            />
          </div>
          <small id="name-help">
            可使用英文字母、数字、连字符、下划线和点。
          </small>
        </div>
        <div className={f.field}>
          <label htmlFor="repo-description">
            描述 <span>（可选）</span>
          </label>
          <input
            id="repo-description"
            name="description"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
            type="text"
            maxLength={350}
          />
        </div>
        <fieldset className={f.visibility}>
          <legend>可见性</legend>
          <div className={f.choices}>
            <label>
              <input
                type="radio"
                name="visibility"
                value="private"
                checked={!isPublic}
                onChange={() => setIsPublic(false)}
              />
              <LockIcon size={17} />
              <span>
                私有<small>仅你和受邀协作者可见</small>
              </span>
            </label>
            <label>
              <input
                type="radio"
                name="visibility"
                value="public"
                checked={isPublic}
                onChange={() => setIsPublic(true)}
              />
              <RepoIcon size={17} />
              <span>
                公开<small>任何人都可以查看</small>
              </span>
            </label>
          </div>
        </fieldset>
        <label className={f.readme}>
          <input
            name="readme"
            type="checkbox"
            checked={includeReadme}
            onChange={(e) => setIncludeReadme(e.target.checked)}
          />
          添加 README 文件
        </label>
        {includeReadme && (
          <ReadmeEditor
            value={markdown}
            onChange={setReadme}
            previewRequest={previewRequest}
          />
        )}
      </fieldset>
      {create.error && <Problem message={create.error.message} />}
      <div className={f.footer}>
        <button type="submit" className={s.primary} disabled={create.isPending}>
          {create.isPending && <SyncIcon className="is-spinning" size={15} />}
          {create.isPending ? "正在创建…" : "创建仓库"}
        </button>
      </div>
    </form>
  );
}

export function NewRepository({ prefill }: { prefill: Prefill }) {
  const account = useAccount();
  const login = account.data?.login;
  return (
    <DockFrame>
      <header className={s.heading}>
        <h1>新建仓库</h1>
      </header>
      {account.isPending && <LoadingState label="正在读取 GitHub 账号…" />}
      {account.error && (
        <Problem
          message={account.error.message}
          retry={() => void account.refetch()}
        />
      )}
      {login && <RepositoryForm key={login} owner={login} prefill={prefill} />}
      {login === null && (
        <GitHubLogin disconnected={account.data?.disconnected === true} />
      )}
    </DockFrame>
  );
}
