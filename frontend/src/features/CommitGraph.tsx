import { GitMergeIcon, HistoryIcon } from "@primer/octicons-react";
import { dateLabel, type GitState, type Commit } from "@/lib/api/desktop";
import s from "./Dock.module.css";
import g from "./GitWorkspace.module.css";

interface Lane {
  sha: string;
  color: number;
}
interface Edge {
  from: number;
  to: number;
  color: number;
}
const colors = [
  "#0969da",
  "#8250df",
  "#1a7f37",
  "#bc4c00",
  "#bf3989",
  "#096b75",
];

function graph(commits: Commit[]) {
  const lanes: (Lane | null)[] = [];
  let color = 0,
    width = 1;
  function free() {
    const index = lanes.indexOf(null);
    return index < 0 ? lanes.length : index;
  }
  const rows = commits.map((commit) => {
    const incoming = lanes.findIndex((l) => l?.sha === commit.sha);
    const column = incoming < 0 ? free() : incoming;
    const node = lanes[column] ?? { sha: commit.sha, color: color++ };
    const through = lanes.flatMap((l, i) =>
      l && i !== column ? [{ from: i, to: i, color: l.color }] : [],
    );
    lanes[column] = null;
    const parents: Edge[] = commit.parents.map((sha, i) => {
      let to = lanes.findIndex((l) => l?.sha === sha);
      if (to < 0) {
        to = i === 0 ? column : free();
        lanes[to] = { sha, color: i === 0 ? node.color : color++ };
      }
      return { from: column, to, color: lanes[to]!.color };
    });
    width = Math.max(width, lanes.length);
    return {
      commit,
      column,
      incoming: incoming >= 0,
      color: node.color,
      through,
      parents,
    };
  });
  return { rows, width: 24 + 16 * (width - 1) };
}

export function CommitGraph({ state }: { state: GitState }) {
  const { rows, width } = graph(state.commits);
  const refs = new Map<string, string[]>();
  for (const branch of state.branches) {
    const labels = refs.get(branch.sha) ?? [];
    labels.push(branch.name);
    refs.set(branch.sha, labels);
  }
  const x = (lane: number) => 12 + 16 * lane;
  return (
    <section className={s.list + " page-enter"} aria-label="提交历史图">
      <header>
        <span>
          <HistoryIcon size={15} /> 提交历史
        </span>
        <small>
          {state.more_commits ? "最近 60 条" : rows.length + " 条提交"}
        </small>
      </header>
      {!rows.length && <div className={s.empty}>这个仓库还没有提交。</div>}
      <div className={g.graphScroll}>
        <ol className={g.graph} style={{ minWidth: "min(100%, 360px)" }}>
          {rows.map(({ commit, column, incoming, color, through, parents }) => (
            <li
              key={commit.sha}
              style={{
                gridTemplateColumns: width + "px minmax(165px, 1fr) auto",
              }}
            >
              <svg
                aria-hidden
                width={width}
                height={64}
                viewBox={"0 0 " + width + " 64"}
                preserveAspectRatio="none"
              >
                {through.map((e) => (
                  <path
                    key={e.from}
                    d={`M ${x(e.from)} 0 V 64`}
                    stroke={colors[e.color % colors.length]}
                  />
                ))}
                {incoming && (
                  <path
                    d={`M ${x(column)} 0 V 32`}
                    stroke={colors[color % colors.length]}
                  />
                )}
                {parents.map((e) => (
                  <path
                    key={e.to}
                    d={`M ${x(e.from)} 32 C ${x(e.from)} 48 ${x(e.to)} 48 ${x(e.to)} 64`}
                    stroke={colors[e.color % colors.length]}
                  />
                ))}
                <circle
                  cx={x(column)}
                  cy={32}
                  r={commit.parents.length > 1 ? 5 : 4}
                  fill={colors[color % colors.length]}
                />
              </svg>
              <div className={g.commitText}>
                <strong title={commit.subject}>
                  {commit.subject || "（无提交标题）"}
                </strong>
                <div>
                  {commit.parents.length > 1 && (
                    <span title="合并提交">
                      <GitMergeIcon size={12} />
                      合并
                    </span>
                  )}
                  {commit.sha === state.head_sha && <b>HEAD</b>}
                  {refs.get(commit.sha)?.map((ref) => (
                    <b key={ref}>{ref}</b>
                  ))}
                  <small>
                    {commit.author} · {dateLabel(commit.date)}
                  </small>
                </div>
              </div>
              <code title={commit.sha}>{commit.sha.slice(0, 7)}</code>
            </li>
          ))}
        </ol>
      </div>
    </section>
  );
}
