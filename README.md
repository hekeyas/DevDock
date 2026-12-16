<h1 align="center"><img src="site/public/mark.svg" width="35" height="35" alt="" /> DevDock</h1>

<p align="center"><strong>从源码到图谱，一气呵成。</strong></p>

<p align="center">
  <a href="#让-ai-安装-devdock">AI 安装</a> ·
  <a href="#启动">手动安装</a> ·
  <a href="#项目脉络图">排查案例</a> ·
  <a href="#项目-agent">Agent 实录</a> ·
  <a href="docs/workbench.md">使用指南</a> ·
  <a href="https://68.233.124.141/">官网</a>
</p>

用户点了「退货」，是哪一行代码把库存加了回来？

**DevDock 是一款在本机运行的 Git 工作台。** 它把源码整理成可编辑的功能图谱。你可以沿着图谱追到具体代码，让项目 Agent 试改、跑测试，再亲自审阅补丁，决定是否提交和推送。

## 让 AI 安装 DevDock

在 macOS、Linux 或 Windows x64（预览版）上，把下面这段话复制给能操作本机终端的 **Codex、Claude Code** 等编程助手。装工作台无需先配置模型。

```text
请在本机安装并启动 DevDock。
仓库地址为 https://github.com/hekeyas/DevDock
复用已有仓库或克隆到新目录，先读根目录的 INSTALL.md，再检查环境、补齐依赖。保留现有代码和数据，提权或端口冲突时先问我。
按当前系统的安装指南验证工作台，告诉我验收结果、访问地址和停止方法。
```

[查看安装流程与故障处理](INSTALL.md) · [自己动手安装](#启动) · [用 DevDock 部署其他项目](#ai-部署)

## 一图看懂 DevDock

![以项目 Agent 为中心的 DevDock 功能图谱。左侧是功能图谱与代码编辑器，右侧是审阅补丁和验证草稿。](docs/examples/feature-map.svg)

上图由 DevDock 自己导出。**展开下方图谱**，点「验证草稿」查看上下游。想让卡片原地切换？[下载交互版 HTML](https://github.com/hekeyas/DevDock/raw/refs/heads/main/docs/examples/feature-map.html)，用浏览器离线打开。

<!-- devdock-map:start -->

<details><summary>浏览功能图谱 · 10 个功能 · 14 条关联</summary>

<h3><a name="dd-gp2qjf"></a>DevDock · 功能图谱</h3>

<p>从图谱或编辑器发起任务，在副本里验证，在工作区里确认。</p>

<p><strong>10 个功能 · 14 条关联</strong>　点击功能查看上下游，沿两侧链接继续浏览。</p>

<p><strong>主要流程</strong>　<a href="#dd-gp2qjf-tz322w">导入仓库</a> → <a href="#dd-gp2qjf-1a1gxho">功能图谱</a> → <a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a> → <a href="#dd-gp2qjf-19t3vch">审阅补丁</a> → <a href="#dd-gp2qjf-1ufvc8t">测试与提交</a></p>

<p><strong>认识项目</strong>　<a href="#dd-gp2qjf-tz322w">导入仓库</a> · <a href="#dd-gp2qjf-1a1gxho">功能图谱</a> · <a href="#dd-gp2qjf-93xz92">查看源码</a> · <a href="#dd-gp2qjf-vfpq50">代码编辑器</a></p>

<p><strong>整理与分享</strong>　<a href="#dd-gp2qjf-pp9tbd">编辑图谱</a> · <a href="#dd-gp2qjf-d7nfak">嵌入 README</a></p>

<p><strong>修改与验证</strong>　<a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a> · <a href="#dd-gp2qjf-187f9a">验证草稿</a> · <a href="#dd-gp2qjf-19t3vch">审阅补丁</a> · <a href="#dd-gp2qjf-1ufvc8t">测试与提交</a></p>

<p><a name="dd-gp2qjf-1d9wr9b"></a><strong>项目 Agent</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-1a1gxho">功能图谱</a><br><a href="#dd-gp2qjf-vfpq50">代码编辑器</a></td>
<td align="center"><strong>项目 Agent</strong><br>根据目标查图谱、读源码、制定计划，在草稿中试改。</td>
<td><a href="#dd-gp2qjf-187f9a">验证草稿</a><br><a href="#dd-gp2qjf-19t3vch">审阅补丁</a></td>
</tr></tbody></table>
<details><summary>查看 4 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-1a1gxho">功能图谱</a>　带入功能与上下游 · 从选中功能开始查证，图谱过期时重新核实源码位置。</li>
<li>来自 <a href="#dd-gp2qjf-vfpq50">代码编辑器</a>　带入当前文件 · 结合文件内容和所在目录的项目指引处理请求。</li>
<li>影响 <a href="#dd-gp2qjf-187f9a">验证草稿</a>　试跑与纠错 · Agent 根据项目选择验证方式，命令执行前由你授权。</li>
<li>影响 <a href="#dd-gp2qjf-19t3vch">审阅补丁</a>　生成逐行差异 · 即使无法运行验证，仍可先检查草稿，留意未验证的部分。</li>
</ul></details>

<p><a name="dd-gp2qjf-tz322w"></a><strong>导入仓库</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right">—</td>
<td align="center"><strong>导入仓库</strong><br>打开现有 Git 目录或 worktree，也可以从 GitHub 克隆。</td>
<td><a href="#dd-gp2qjf-1a1gxho">功能图谱</a><br><a href="#dd-gp2qjf-vfpq50">代码编辑器</a><br><a href="#dd-gp2qjf-1ufvc8t">测试与提交</a></td>
</tr></tbody></table>
<details><summary>查看 3 条关联的动作与影响</summary>
<ul>
<li>影响 <a href="#dd-gp2qjf-1a1gxho">功能图谱</a>　分析源码 · 先浏览本地线索，需要功能草稿时再调用模型。</li>
<li>影响 <a href="#dd-gp2qjf-vfpq50">代码编辑器</a>　打开工作区 · 编辑器直接使用导入的目录。</li>
<li>影响 <a href="#dd-gp2qjf-1ufvc8t">测试与提交</a>　检查已有改动 · 也能直接操作工作区，无需生成补丁或调用模型。</li>
</ul></details>

<p><a name="dd-gp2qjf-1a1gxho"></a><strong>功能图谱</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-tz322w">导入仓库</a><br><a href="#dd-gp2qjf-pp9tbd">编辑图谱</a></td>
<td align="center"><strong>功能图谱</strong><br>按用户能完成的任务梳理流程，点开功能查看它的来源和影响。</td>
<td><a href="#dd-gp2qjf-93xz92">查看源码</a><br><a href="#dd-gp2qjf-pp9tbd">编辑图谱</a><br><a href="#dd-gp2qjf-d7nfak">嵌入 README</a><br><a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a></td>
</tr></tbody></table>
<details><summary>查看 6 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-tz322w">导入仓库</a>　分析源码 · 先浏览本地线索，需要功能草稿时再调用模型。</li>
<li>来自 <a href="#dd-gp2qjf-pp9tbd">编辑图谱</a>　保存图谱 · 个人版本优先显示，重新生成草稿会保留它。</li>
<li>影响 <a href="#dd-gp2qjf-93xz92">查看源码</a>　核对依据 · 从功能说明或关联跳到对应的源码片段。</li>
<li>影响 <a href="#dd-gp2qjf-pp9tbd">编辑图谱</a>　校订草稿 · 调整功能、主题、主流程和关系方向。</li>
<li>影响 <a href="#dd-gp2qjf-d7nfak">嵌入 README</a>　导出图谱 · 优先导出已保存的个人版本，也可直接使用模型草稿。</li>
<li>影响 <a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a>　带入功能与上下游 · 从选中功能开始查证，图谱过期时重新核实源码位置。</li>
</ul></details>

<p><a name="dd-gp2qjf-93xz92"></a><strong>查看源码</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-1a1gxho">功能图谱</a></td>
<td align="center"><strong>查看源码</strong><br>沿着有依据的关联查看文件和行号，核对图上的说法。</td>
<td><a href="#dd-gp2qjf-vfpq50">代码编辑器</a></td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-1a1gxho">功能图谱</a>　核对依据 · 从功能说明或关联跳到对应的源码片段。</li>
<li>影响 <a href="#dd-gp2qjf-vfpq50">代码编辑器</a>　继续阅读 · 打开对应文件，查看前后文。</li>
</ul></details>

<p><a name="dd-gp2qjf-vfpq50"></a><strong>代码编辑器</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-tz322w">导入仓库</a><br><a href="#dd-gp2qjf-93xz92">查看源码</a></td>
<td align="center"><strong>代码编辑器</strong><br>在浏览器里编辑本机文件，Windows 使用桌面版 VS Code。</td>
<td><a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a></td>
</tr></tbody></table>
<details><summary>查看 3 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-tz322w">导入仓库</a>　打开工作区 · 编辑器直接使用导入的目录。</li>
<li>来自 <a href="#dd-gp2qjf-93xz92">查看源码</a>　继续阅读 · 打开对应文件，查看前后文。</li>
<li>影响 <a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a>　带入当前文件 · 结合文件内容和所在目录的项目指引处理请求。</li>
</ul></details>

<p><a name="dd-gp2qjf-pp9tbd"></a><strong>编辑图谱</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-1a1gxho">功能图谱</a></td>
<td align="center"><strong>编辑图谱</strong><br>给功能改名、补充遗漏的关联，把校订结果保存在本机。</td>
<td><a href="#dd-gp2qjf-1a1gxho">功能图谱</a></td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-1a1gxho">功能图谱</a>　校订草稿 · 调整功能、主题、主流程和关系方向。</li>
<li>影响 <a href="#dd-gp2qjf-1a1gxho">功能图谱</a>　保存图谱 · 个人版本优先显示，重新生成草稿会保留它。</li>
</ul></details>

<p><a name="dd-gp2qjf-d7nfak"></a><strong>嵌入 README</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-1a1gxho">功能图谱</a></td>
<td align="center"><strong>嵌入 README</strong><br>导出页内导航、离线交互网页、Mermaid 或 SVG。</td>
<td>—</td>
</tr></tbody></table>
<details><summary>查看 1 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-1a1gxho">功能图谱</a>　导出图谱 · 优先导出已保存的个人版本，也可直接使用模型草稿。</li>
</ul></details>

<p><a name="dd-gp2qjf-187f9a"></a><strong>验证草稿</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a></td>
<td align="center"><strong>验证草稿</strong><br>授权后在离线副本中执行命令。模型可以根据输出修正草稿并复测。</td>
<td><a href="#dd-gp2qjf-19t3vch">审阅补丁</a></td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a>　试跑与纠错 · Agent 根据项目选择验证方式，命令执行前由你授权。</li>
<li>影响 <a href="#dd-gp2qjf-19t3vch">审阅补丁</a>　对照执行结果 · 在补丁上方展开任务记录，核对命令、耗时和退出码。</li>
</ul></details>

<p><a name="dd-gp2qjf-19t3vch"></a><strong>审阅补丁</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a><br><a href="#dd-gp2qjf-187f9a">验证草稿</a></td>
<td align="center"><strong>审阅补丁</strong><br>核对逐行差异，确认应用后才会写入真实工作区。</td>
<td><a href="#dd-gp2qjf-1ufvc8t">测试与提交</a></td>
</tr></tbody></table>
<details><summary>查看 3 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-1d9wr9b">项目 Agent</a>　生成逐行差异 · 即使无法运行验证，仍可先检查草稿，留意未验证的部分。</li>
<li>来自 <a href="#dd-gp2qjf-187f9a">验证草稿</a>　对照执行结果 · 在补丁上方展开任务记录，核对命令、耗时和退出码。</li>
<li>影响 <a href="#dd-gp2qjf-1ufvc8t">测试与提交</a>　应用修改 · 检查当前工作区，确认要纳入提交的文件。</li>
</ul></details>

<p><a name="dd-gp2qjf-1ufvc8t"></a><strong>测试与提交</strong>　<a href="#dd-gp2qjf">↑ 功能索引</a></p>
<table>
<thead><tr><th>来源功能 →</th><th>中心功能</th><th>→ 影响的功能</th></tr></thead>
<tbody><tr>
<td align="right"><a href="#dd-gp2qjf-19t3vch">审阅补丁</a><br><a href="#dd-gp2qjf-tz322w">导入仓库</a></td>
<td align="center"><strong>测试与提交</strong><br>在工作区运行检查，选定文件、核对分支，再确认提交或推送。</td>
<td>—</td>
</tr></tbody></table>
<details><summary>查看 2 条关联的动作与影响</summary>
<ul>
<li>来自 <a href="#dd-gp2qjf-19t3vch">审阅补丁</a>　应用修改 · 检查当前工作区，确认要纳入提交的文件。</li>
<li>来自 <a href="#dd-gp2qjf-tz322w">导入仓库</a>　检查已有改动 · 也能直接操作工作区，无需生成补丁或调用模型。</li>
</ul></details>

</details>

<!-- devdock-map:end -->

## 项目脉络图

### 两件衬衫，怎么退回来三件？

订单 `8042` 买了两件衬衫，顾客分两次退回。仓库收到第一件，发出退货明细 `R17`。库存服务记了账，回执却丢了。消息队列又发了一遍 `R17`，下午才来了第二件的 `R18`。

| 入库规则 | 10:02 · R17 | 10:03 · R17 重发 | 15:26 · R18 | 最终库存变化 |
| --- | :---: | :---: | :---: | --- |
| 每条消息都入账 | +1 | +1 | +1 | 多了 1 件 |
| 按订单号去重 | +1 | 跳过 | 跳过 | 少了 1 件 |
| 按退货明细号去重 | +1 | 跳过 | +1 | **正好 2 件** |

在这个例子里，一条明细对应一次入库。要查清问题，得先找出**谁发消息、谁重试、谁记账**。

[官网的交互案例](https://68.233.124.141/#features)演示了如何排查切换分支后文件列表未更新的问题。也可以[在本机运行演示](site/README.md#本地预览与测试)，查看[模拟数据和缓存逻辑](site/public/site.js)。

在自己的仓库里，从「本地仓库 → 项目脉络图」开始。

1. **先看全局。** 点击「生成草稿」，模型根据源码归纳用户能完成的任务。按主题看主流程，切到「全部操作」查看折叠起来的细节。
2. **按图索骥。** 选中一个功能，沿上下游关系查看动作和影响。点击源码依据，核对文件与行号。遇到动态调用，展开「分析记录」查看哪些代码参与了分析。
3. **查漏补缺。** 点击「编辑图谱」，改名称、补关系、调方向，再保存为「我的图谱」。个人版本保存在本机，重新生成草稿也会保留。
4. **顺藤摸瓜。** 跨目录追调用链，或在「跨仓库依赖」里找出可能提供某个包的本地项目。依赖声明提供排查线索，实际运行路径还要结合源码核实。

静态分析覆盖 Python、Java、JavaScript、TypeScript、Vue 等项目。各语言能提取的线索不同，动态路由、运行时注入和同名重载可能缺失。详见[分析范围与校验规则](docs/workbench.md#分析与校验)、[Java 项目](docs/workbench.md#java-项目)和[跨仓库依赖](docs/workbench.md#跨仓库依赖)。

## 项目 Agent

### 先找代码，再问个明白

在项目对话框输入「退货入库时，怎么避免重复入账？」，点 **定位源码**。DevDock 会在本地列出相关文件、行号和匹配原因。点开候选就能看上下文。这个操作不调用模型，也不创建会话。

![示例仓库中的本地源码定位与原文预览](docs/images/source-search.png)

这个例子里，第 6 行只判断了订单号。同一订单分两次退货，第二次也会被拦下。补上这个线索再发送，让 Agent 继续查。回答里可以分别查看模型引用的位置和其余检索候选。

想知道检索有多准？[查看四个仓库的对照结果和复现方法](docs/retrieval.md)。

### 把验收条件也交代清楚

在功能说明旁点击「交给项目 Agent」，或直接在项目对话中描述目标。比如，接着上面的退货案例，可以这样问。

> 追踪退货通知到库存入账的流程。重复投递同一条明细只能入账一次，同一订单的两条不同明细都要入账。先补回归测试，再修复并复测。列出你改了哪里，还有哪些情况没验证。

Codex 在一次原生会话内连续调用 DevDock 工具。同一个聊天里追问，能接着上轮继续。切换到其他模型时，任务交给 DeerFlow 执行。两条路径共用相同的工具权限、命令确认和补丁审阅。

项目 Agent 会参考你保存的图谱，按需查询上下游、搜索引用、读源码、制定计划并修改草稿。没有功能图谱时，它可以从本地线索和文件入手。图谱过期时，旧行号会被舍弃。

### 一次修复，时间花在哪儿了？

展开项目对话中的「执行轨迹」，可以按模型请求、工具调用和异常筛选。下图来自一次真实 Codex CLI 测试。测试仓库把整张订单当成唯一键，导致第二条退货明细被漏掉。Agent 先复现断言失败，改完后用同一条命令跑通测试。

![项目 Agent 的执行轨迹，列出模型请求用量、工具执行和等待确认耗时](docs/images/agent-trace.png)

上图记录的是早期浏览器实测。新版另外跑了四道端到端任务，涵盖只读定位、跨文件修改、失败重试和拒绝授权，每题分别开启和关闭源码检索。固定模型和推理强度后，两版均通过 **8/8**。累计耗时从 **458.1 秒降至 159.7 秒**，输入与输出 Token 从 **506,392 降至 206,586**。这是单次小样本对照。查看[评测条件与运行方法](docs/agent-evaluation.md)，或[下载交互报告](docs/examples/agent-runtime-comparison.html)核对两版的每一步。

### 一次没过，再看一眼

下图是一个**本地博客测试仓库**的实录。把标题改成 `DevDock` 时，第一版写成了 `Devdock`。标题断言失败，修正大小写后，同一条 Node.js 测试命令的退出码从 `1` 变成了 `0`。此时补丁仍在等待审阅。

![项目 Agent 的任务记录，包含图谱关联、执行计划、两次测试结果和待应用的补丁](docs/images/agent-task.png)

截图使用离线模型替身驱动测试，命令由本机实际执行。想看另一个可复现的例子，可以阅读[按件计费的自动化测试](backend/tests/test_agent_task.py)。

| 阶段 | Agent 可以做什么 | 你决定什么 |
| --- | --- | --- |
| 调查 | 查图谱、搜引用、阅读相关文件和目录指引 | 在「本次上下文」核对它读了什么 |
| 试改 | 在内存中维护草稿，提出验证命令 | 允许这一次、允许本轮，或跳过本轮命令 |
| 验证 | 在离线副本中执行命令，根据结果修正并重试 | 展开「任务记录」，核对命令、耗时、退出码和未验证项 |
| 应用 | 生成逐行差异，在写入前重新检查分支和文件 | 点击「应用修改」才写入工作区 |
| 提交 | 展示文件、差异、分支与推送目标 | 选择文件，确认提交或推送 |

<details>
<summary>查看补丁对比与提交界面</summary>

![Agent 专注模式，右侧显示 blog.js 的补丁，提交列表只勾选了 blog.js](docs/images/agent-review.png)

上图中，已有的 `notes.md` 改动没有被勾选。提交按整份文件进行，选中前请查看差异。也可以直接点「测试与提交」，或发送 `/test`、`/commit`、`/push`，无需模型参与。

</details>

**两种执行环境要分清。** Agent 每次试跑都使用新的离线副本，命令生成的文件随副本清理。「测试与提交」里的检查直接在真实工作区运行，仓库脚本可能修改文件或访问网络。只在可信项目中运行。详见[命令授权和执行限制](docs/workbench.md#让项目-agent-执行任务)。

## AI 部署

装好工作台后，打开想部署的本地仓库，点 **AI 部署 → 开始识别**，或在项目 Agent 输入 `/部署`。DevDock 读取项目文档、构建脚本和源码，分开列出可以独立启动的应用、所需配置、安装命令及其依据。

单进程 HTTP 应用可在核对命令后从本机临时副本安装、构建、启动和验收。你可以调整端口、查看日志、打开应用并停止清理。请只运行可信项目，命令拥有当前用户权限。多服务系统和远程服务器提供手动部署清单。详见[安装部署流程、运行边界与验证记录](docs/ai-deployment.md)。

## 启动

### 先把工作台跑起来

管理仓库、查看提交、阅读静态依赖和编辑代码都可以跳过模型配置。

#### Windows x64（原生预览版）

准备 Git for Windows、Python 3.9+、uv、Node.js 22、pnpm 10.26.2 和 PostgreSQL 16 或 17。用普通用户打开 PowerShell，无需安装 WSL 或 Make。

```powershell
git clone https://github.com/hekeyas/DevDock.git
cd DevDock
python scripts/setup.py setup
```

打开 [本地工作台](http://127.0.0.1:3100)。在同一目录运行 `python scripts/setup.py verify` 检查服务，运行 `python scripts/setup.py stop` 停止。再次启动只需执行最后一行。

Windows 使用桌面版 VS Code 打开项目和文件。Agent 可以查阅代码、准备补丁，暂不支持离线执行命令。需要运行测试时，可在「测试与提交」中确认并执行。详见 [Windows 安装指南](INSTALL.md#windows-x64预览版)。

#### macOS / Linux

| 用途 | 准备 |
| --- | --- |
| 仓库与启动脚本 | Git、Make、Bash、curl、tar、lsof、ps。连接 GitHub 时再安装 `gh` |
| 前端 | Node.js 22、pnpm 10（项目锁定 10.26.2） |
| 后端 | uv 按仓库配置准备 Python 3.12。安装助手使用系统 Python 3.9+ |
| 数据库 | PostgreSQL 16 服务端和命令行工具，或已有的 PostgreSQL 实例 |
| Agent 离线执行 | macOS 使用 `sandbox-exec`，Linux 需要可用的 `/usr/bin/bwrap`。缺少隔离环境时仍可阅读源码和准备补丁 |

```sh
git clone https://github.com/hekeyas/DevDock.git
cd DevDock
make setup
```

`make setup` 检查环境、安装依赖和编辑器，启动本地数据库与工作台，并等待验收通过。在同一目录运行 `make verify` 复查，`make stop` 停止，`make setup` 再次启动。偏好前台运行时，可改用 `make install` 和 `make dev`，按 `Ctrl+C` 停止。

启动后打开 [本地工作台](http://localhost:3100)，选择「导入仓库」打开已有 Git 目录或 worktree，也可登录 GitHub 后克隆仓库。按 `⌘ K` 或 `Ctrl K` 快速跳转。

<details>
<summary>数据库、端口与日志</summary>

- Windows 的独立数据库位于 `.local/postgres-win`，仅监听 `127.0.0.1:5442`，备份时请一并保留 `.local/postgres-win.key`。
- macOS 和 Linux 的默认数据库位于 `.local/postgres`，通过私有 Unix 套接字连接。macOS 可用 `brew install postgresql@16` 安装。Linux 请确保 `pg_ctl`、`initdb`、`psql` 和 `createdb` 在 `PATH` 中。
- macOS 和 Linux 使用已有数据库时，先核对目标，再用 `make install` 和 `make dev`。在启动前将 `DATABASE_URL` 设为 DevDock 专用数据库的 `postgresql+psycopg://...` 地址。启动脚本会执行迁移。
- 前端使用 `3100`，后端使用 `8100`。可打开 [API 文档](http://localhost:8100/docs)，或查看 `.local/web.log`、`.local/api.log` 和 `.local/checkouts.log`。

</details>

## 设置

### 启用功能图谱和 Agent

**本机 Codex** 直接使用已登录的 Codex CLI。先运行 `codex login`，确认 `codex app-server --help` 可用。工作台对话、项目任务和图谱生成都可单独使用 Codex。已验证版本为 `0.178.0-alpha.5`，动态工具接口仍在演进。

**其他模型** 通过 DeerFlow Harness 执行。需要这些模型时，从 DevDock 根目录运行以下命令，准备相邻的 `deer-flow` 目录。

```sh
git clone https://github.com/bytedance/deer-flow.git ../deer-flow
git -C ../deer-flow checkout --detach 83f1776cb11f88bad568ad06c597bf9e2c685d16
uv sync --directory ../deer-flow/backend --locked --no-dev --python 3.12
```

已有兼容环境时，可在启动前设置 `DEVDOCK_DEERFLOW_PYTHON` 指向对应的 Python。无需启动 DeerFlow 网页或网关。

- **默认模型**　使用本机已登录的 Codex CLI。也可以在 [Agent 配置](http://localhost:3100/settings?tab=agents) 中添加其他模型服务并测试连接。
- **项目偏好**　在仓库详情打开「项目指引与记忆」，为不同项目指定模型和约定。比如，让一个项目始终用 pnpm，另一个项目先读贡献指南。
- **两种对话**　工作台 Agent 负责查找仓库、查看改动和委派只读调查。项目 Agent 在当前仓库里查证和修改。侧栏、浮窗和专注模式可随时切换。

**数据会去哪儿？** 工作区、个人图谱和会话保存在本机。使用远程模型时，相关源码、图谱线索和已授权命令的输出片段会发给所选服务。小型项目的图谱分析可能包含索引范围内的全部非空行。请先确认仓库的数据使用要求。

## 在 GitHub README 中展示

在「项目脉络图」点击「嵌入 README」。有「我的图谱」时优先导出个人版本，否则使用模型草稿。

| 想要的效果 | 选择 | 本仓库示例 |
| --- | --- | --- |
| 读者留在 GitHub，沿功能名跳到另一张关系卡 | README 导航 | 展开本页开头的「浏览功能图谱」 |
| 点击相邻功能，原地切换中心 | 独立 HTML | [下载后离线打开](https://github.com/hekeyas/DevDock/raw/refs/heads/main/docs/examples/feature-map.html) · [查看 HTML 文件](docs/examples/feature-map.html) |
| 在文档中放一张概览 | SVG 或 Mermaid | [以项目 Agent 为中心的 SVG](docs/examples/feature-map.svg) |

GitHub 会[过滤 README 中的脚本](https://github.com/github/markup)，页内导航使用[自定义锚点](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax#custom-anchors)。独立 HTML 自带样式，下载后无需启动服务。导出内容不含源码引用，功能名称和描述仍可能涉及内部信息，发布前请核对。

本页图谱使用[同一份示例数据](docs/examples/export.mjs)生成。更新自己的 README 时，请替换包含首尾 `devdock-map` 注释的整个区块，并同步更新用到的 HTML 或 SVG。

## 开发与部署

| 从哪里读起 | 源码与文档 |
| --- | --- |
| 工作台怎么协作 | [工作台指南](docs/workbench.md) · [项目架构与源码入口](DevDock项目总结.md) |
| 图谱如何生成、保存、导出 | [生成与校验](backend/app/services/map_agent.py) · [手动编辑](backend/app/services/map_edits.py) · [功能视图](frontend/src/features/FeatureMap.tsx) · [README 导出](frontend/src/features/MapReadme.tsx) |
| Agent 如何选上下文、执行和验证 | [图谱检索](backend/app/services/agent_graph.py) · [源码检索](backend/app/services/agent_retrieval.py) · [任务工具](backend/app/services/agent_task.py) · [隔离执行](backend/app/services/agent_sandbox.py) · [补丁审阅](backend/app/services/project_agent.py) |
| 怎样单独部署介绍页 | [官网本地预览、部署和 HTTPS 配置](site/README.md) |

前端使用 Next.js、TypeScript、Primer 和 TanStack Query，后端使用 FastAPI、SQLAlchemy 和 PostgreSQL。工作台默认只监听本机。公网官网仅展示样例，与本地仓库、编辑器和模型配置分开部署。

## 检查

完整后端测试包含一次离线 DeerFlow SDK 集成测试。请先按[模型设置](#设置)准备 DeerFlow 环境。单独验证安装助手只需 Python 3.9+。

Windows 可运行 `python -m unittest scripts.test_setup scripts.test_windows`。在没有 `.local` 的全新测试副本中，可运行 `python scripts/windows_smoke.py` 检查安装、导入、分支切换、源码定位、编辑器链接、停止和重启。详见 [Windows 自动化测试](.github/workflows/windows.yml)。

macOS 和 Linux 可运行以下检查。

```sh
python3 -m unittest scripts.test_setup scripts.test_windows
# 在固定版本上运行 DevDock 自测，不调用模型
make eval
# 任务回放会在临时仓库内运行测试，不调用模型
make eval-agent
(cd backend && .venv/bin/python -m unittest discover -s tests)
(cd frontend && pnpm test:readme && pnpm typecheck && pnpm build)
# 可选：重新生成本页图谱、SVG 和独立 HTML，本例使用 Node.js 22.14
node --experimental-strip-types docs/examples/export.mjs
# 仅检查独立官网需要 Go 1.26 或更高版本
(cd site && go test ./...)
```
