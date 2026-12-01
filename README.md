# 网申快填校招与实习数据

此仓库负责网申快填的内部岗位预览。GitHub Actions 每天北京时间 11:17 检查 Job Radar，也可在 Actions 的 **Preview catalog → Run workflow** 手动运行。私有仓库的工作流生成一份带索引的 SQLite 压缩包和预览报告，保存七天。预览成功后，在工作流的 Summary 查看数量、文件大小和变动摘要，在 Artifacts 下载。

主应用跟踪议题见 [ptjworks/resume-form-assistant-plugin#620](https://github.com/ptjworks/resume-form-assistant-plugin/issues/620)。

## 本地使用

需要 Python 3.9+（含标准库 sqlite3）和网络。首次下载约 85 MB 的上游压缩库，构建时请为解压、索引和输出留出磁盘空间。

```sh
python3 -m unittest discover -v
python3 build.py
```

构建器读取 [Job Radar 公共 Release](https://github.com/lijiaqi-AI-Product-Manager/job_radar/releases/tag/data-latest) 的完整性清单，校验岗位库大小与 SHA-256。已验证的压缩库保存在本机 `.cache/`。来源分类取自上游构建时的 main 提交，记录具体 revision；来源目录缺项按未知处理。需要固定评估时间，可传 `--as-of 2026-12-01T12:00:00+08:00`。

输出在 `out/<评估时间>-<内容版本>/`。其中 `jobs.db.gz` 是整包，`preview.json` 包含上游版本、观测基准、两种招聘类型的分组数量以及文件大小和摘要。两个文件全部准备好后一起切换到目标目录。同一输入、评估时间和构建环境可以复算。已缓存的上游包和本地输出由操作者按需清理。

```sh
python3 compare.py path/to/new/jobs.db.gz --previous path/to/old/jobs.db.gz
```

CI 在 `changes.json` 中对比上一次成功缓存的内部候选包，列出新增、内容或来源状态变化、仅刷新观测时间、移出。缓存不存在时输出首次基线提示。按七天规则自然变旧的记录体现在预览分类统计中。

## 消费端约定

- SQLite 包格式 v1。表 `jobs` 保留上游岗位 ID、来源、公司、标题、城市 JSON 数组、渠道、届别、学历、链接、日期、观测时间及缺席计数。表 `sources` 保留来源分类、记录类型、启用状态及最后成功采集时间。个人档案用提供方 `job_radar` 与岗位 ID 关联。
- 只纳入校招与实习，保留截止日未知的记录；排除已明确下架及北京时间当天之前已截止的岗位。企业的网申截止日取 `apply_end`。六个月发布时间窗口可在客户端作为筛选项。
- `build.SEARCH` 给出带动态状态的参考 SQL。客户端绑定当前 UTC 时间与北京时间日期，每次查询时重算时效。最近七天（含边界）观察到、最近一次成功采集仍可见且来源启用的为 `recent`，其余收起到「近期未确认」。卡片展示 `last_seen`。
- `source_notice` 显示「查看公告」，`project_listing` 显示「查看项目列表」，`source_page` 显示「打开原页」。标题与链接来自第三方，作为文本及 HTTP(S) 外链处理。
- 公开 Release、官网清单和桌面端更新器属于后续阶段。公开分发前按来源核对允许展示的字段，结构化索引保留来源与观测时间。见 [上游字段定义](https://github.com/lijiaqi-AI-Product-Manager/job_radar/blob/main/skill/jobradar/references/fields.md) 和 [数据使用说明](https://github.com/lijiaqi-AI-Product-Manager/job_radar/blob/main/docs/DATA-LICENSE.md)。

### 百度详情链接抽查

构建时逐行核对百度来源的岗位 ID、渠道与 URL 模板。将已识别的旧模板转换为官网详情页；遇到未识别的格式，停止生成该候选包并提示核对。日常构建只做离线校验。首次接入、发现用户反馈或模板变化时，从两个渠道各抽样打开原页，同时核对最终 URL 与页面内的岗位编号。跳到 `/jobs/404` 即使返回 HTTP 200 也按失效入口处理。详情可读和申请状态分别判断。
