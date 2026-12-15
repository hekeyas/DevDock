# 项目 Agent 如何定位源码

在项目对话框中输入问题，点「定位源码」可先核对候选。点击「发送」后，模型会得到检索片段，可按需补查和阅读全文。操作示例见[使用指南](workbench.md#定位源码和核对引用)。

## 首次检索能找到什么

这组离线评测回答两个问题。前五名里有没有目标文件？发给模型的片段里有没有标注代码？前者命中 **53/60**，后者命中 **32/60**。两者相差的 21 题中，目标文件已经出现，仍需继续查看其他位置。

| 样本和标注 | 固定提交 | 索引文件 | 首位命中 | 前五命中 | 片段命中 |
| --- | --- | ---: | ---: | ---: | ---: |
| [DevDock](../backend/evals/devdock.json) | [00b1048b](https://github.com/hekeyas/DevDock/tree/00b1048b73a6fa9eebce57332621f5482eb364de) | 164 | 13/24 | 21/24 | 10/24 |
| [Jira Clone](../backend/evals/jira.json) | [26a9e77b](https://github.com/oldboyxx/jira_clone/tree/26a9e77b1789fef9cb43edb5d6018cf1663cf035) | 183 | 5/12 | 11/12 | 8/12 |
| [React RealWorld](../backend/evals/realworld.json) | [f9b47563](https://github.com/unlight/react-typescript-realworld-example-app/tree/f9b47563e68cdd9d647ed8fc617f3c7d98858fee) | 93 | 7/12 | 10/12 | 8/12 |
| [DeerFlow 的 backend/app](../backend/evals/deerflow.json) | [83f1776c](https://github.com/bytedance/deer-flow/tree/83f1776cb11f88bad568ad06c597bf9e2c685d16/backend/app) | 175 | 11/12 | 11/12 | 6/12 |
| **合计** | | **615** | **36/60** | **53/60** | **32/60** |

前三个仓库的 48 题用于开发和调参。检索策略固定后，在 DeerFlow 后端子目录另做了 12 道英文留出题。每个仓库还重复测试了相同的两道无关问题，8 次都返回空候选。无关问题的种类很少，不能据此估计真实误报率。

## 为什么给图谱线索降权

| 排序方式 | 开发集 Hit@5 | 留出集 Hit@5 | 全部 Hit@1 | 全部 Hit@5 | MRR@5 |
| --- | ---: | ---: | ---: | ---: | ---: |
| BM25 | 42/48 | 11/12 | 36/60 | 53/60 | 0.7103 |
| BM25 与直接图谱线索等权 | 39/48 | 11/12 | 22/60 | 50/60 | 0.5258 |
| 按线索来源加权，当前默认 | 42/48 | 11/12 | 36/60 | 53/60 | 0.7089 |

`Issue` 和 `Article` 在许多模块中同时出现。给这类静态线索过高权重，会把只沾边的文件提前。调整后，默认策略与纯 BM25 的首位、前五命中数相同，平均倒数排名略低。保留图谱通道，是为了让用户在图上点选的功能、已保存的关系也能参与定位。这组评测只使用静态图谱，没有衡量人工图谱的收益。

例如，DeerFlow 留出集中有一道题询问运行消息分页何时保留末尾几行。实现位于 `gateway/pagination.py`，前五个候选却包含了分享快照、会话读取等文件。题目涉及的通用词也出现在这些文件里。可在报告中选择「留出集」和「未命中目标文件」检查实际结果。

- **Hit@k** 统计目标文件进入前 k 名的题数。每题只标注一个目标，其他合理位置可能被记作未命中。
- **MRR@5** 对前五名中的目标排名取倒数后求平均，未命中计零。
- **片段命中** 要求目标文件的候选片段包含标注原文。重复文本可能出现在多处，报告展示标注首次出现的行号。
- **计时** 在一次本机运行中，60 题热检索的 P50 为 2.04 ms，P95 为 3.45 ms。计时包含图谱查询、排序和片段读取。单仓库建图及清单读取另需约 143–409 ms，首次建索引和预热查询约 14–225 ms。运行环境和缓存状态会影响结果。界面中的检索耗时只计检索器内部，均不代表完整请求或模型延迟。

样本由项目维护过程中自行标注。评测不执行模型推理、编辑或测试，无法衡量回答正确率、用户任务完成率和节省的开发时间。

## 本地复现

在项目根目录运行。需要 Git、Python 3.12 或 3.13、后端依赖以及前端依赖（解析 JavaScript 和 TypeScript）。安装方式见 [README](../README.md#启动)。无需启动服务或配置模型。

```sh
# 使用当前仓库历史中的固定版本，运行 24 道定位题和两道无关题
make eval
# 生成本地交互报告，并在前五命中少于 21 题时以非零状态退出
make eval EVAL_ARGS="--min-hits 21 --html /tmp/devdock-eval.html"
```

评测程序不会下载仓库。要复现四仓库结果，先准备包含表中提交的本地副本。默认在项目根目录的 `repositories/<owner>/<repo>` 查找。DeerFlow 也可放在与 DevDock 同级的 `deer-flow`。使用现有副本时可跳过克隆，浅克隆需要包含指定提交。

```sh
# 可选，在单独目录准备公开样本
samples="$(mktemp -d)"
git clone --no-checkout https://github.com/oldboyxx/jira_clone.git "$samples/oldboyxx/jira_clone"
git clone --no-checkout https://github.com/unlight/react-typescript-realworld-example-app.git "$samples/unlight/react-typescript-realworld-example-app"
git clone --no-checkout https://github.com/bytedance/deer-flow.git "$samples/bytedance/deer-flow"

make eval EVAL_ARGS="--suite all --repos $samples --html /tmp/devdock-all.html --json" > /tmp/devdock-all.json
```

`--suite core` 运行开发集，`--suite deerflow` 只跑留出集。也可单选 `devdock`、`jira` 或 `realworld`。文件路径以 `backend/` 为起点，建议使用绝对路径。输出中的 `prior` 只重放旧文件清单的前五个路径，旧 Agent 还可以使用图谱、搜索及其他工具，因此不能把它当作旧 Agent 的任务成功率。

[评测程序](../backend/evals/retrieval.py) 用 Git 归档固定版本的普通文件，在临时目录构建索引，先核对标注，再逐题运行各排序方式。不会切换本地分支，也不会执行样本项目的脚本。HTML 可断网查看，包含问题、目标路径、标注字符串和候选位置。

## 从检索到引用

1. **取交集**　只索引 Git 可见、项目图谱已收录且允许 Agent 读取的源码。沿用图谱限制，最多检查 500 个候选文件，单文件上限 256 KiB，源码合计上限 10 MiB。大型项目可能只覆盖部分源码。
2. **切分和排序**　[检索器](../backend/app/services/agent_retrieval.py) 对 24 行的窗口建立倒排索引，拆分驼峰和下划线，中文按相邻双字匹配。每行最多索引前 800 字符。每个文件按最佳窗口的 BM25 分数参加排序。
3. **合并排名**　采用加权倒数排名融合（RRF），每路贡献为权重除以 `8 + 排名`。BM25 权重为 1，用户选中的文件或功能为 1.25，已保存图谱为 0.55，模型草稿为 0.30，静态线索为 0.08，相邻引用为 0.04。等权对照将直接线索调为 1、相邻引用调为 0.35。默认概览和过期图谱中的旧位置不参与加权。
4. **限制上下文**　初次最多五个文件，每段以匹配行为中心，向前后各取至多九行，总长不超过 800 字符。模型可用 `retrieve` 追加两次，每次最多三个文件，跳过已经编辑的草稿。修改已有文件前仍需调用 `read_file`。完整读取和补丁沿用 48 KiB 的单文件限制。
5. **保留可核对的来源**　索引按仓库、图谱版本和可见路径复用，最多缓存两个索引。取片段时重新校验源码摘要。回答只标记本轮实际发出的引用编号，检索记录保存位置与匹配原因，省略片段正文。引用编号证明该片段曾提供给模型，论断仍需对照原文判断。工作区版本变化时，旧引用会提示重新定位。

使用「定位源码」不会调用模型。发送正式问题或发起只读调查时，检索片段可进入已配置模型的上下文。
