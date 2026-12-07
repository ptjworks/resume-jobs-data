# 网申快填校招与实习数据

此仓库负责网申快填的校招和实习岗位包。GitHub Actions 每天北京时间 11:17 和 17:17 检查 Job Radar，第二次用于补上白天较晚到达的更新。也可以从 **Preview catalog → Run workflow** 手动生成候选包。工作流的 Summary 列出岗位数量、包大小和数据时间。Artifacts 提供候选包与发布清单，保留七天。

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

上述命令可在本机比较两个内部候选包，查看新增、内容或来源状态变化、仅刷新观测时间及移出数量。

## 消费端约定

- SQLite 包格式 v1。表 `jobs` 保留上游岗位 ID、来源、公司、标题、城市 JSON 数组、渠道、届别、学历、链接、日期、观测时间及缺席计数。表 `sources` 保留来源分类、记录类型、启用状态及最后成功采集时间。个人档案用提供方 `job_radar` 与岗位 ID 关联。
- 只纳入校招与实习，保留截止日未知的记录；排除已明确下架及北京时间当天之前已截止的岗位。企业的网申截止日取 `apply_end`。六个月发布时间窗口可在客户端作为筛选项。
- `build.SEARCH` 给出带动态状态的参考 SQL。客户端绑定当前 UTC 时间与北京时间日期，每次查询时重算时效。最近七天（含边界）观察到、最近一次成功采集仍可见且来源启用的为 `recent`，其余收起到「近期未确认」。卡片展示 `last_seen`。
- `source_notice` 显示「查看公告」，`project_listing` 显示「查看项目列表」，`source_page` 显示「打开原页」。标题与链接来自第三方，作为文本及 HTTP(S) 外链处理。
- 公开岗位包使用本页下方的 v2 格式。详情和投递入口以招聘原页为准。见 [上游字段定义](https://github.com/lijiaqi-AI-Product-Manager/job_radar/blob/main/skill/jobradar/references/fields.md) 和 [数据使用说明](https://github.com/lijiaqi-AI-Product-Manager/job_radar/blob/main/docs/DATA-LICENSE.md)。

### 百度详情链接抽查

构建时逐行核对百度来源的岗位 ID、渠道与 URL 模板。将已识别的旧模板转换为官网详情页；遇到未识别的格式，停止生成该候选包并提示核对。日常构建只做离线校验。首次接入、发现用户反馈或模板变化时，从两个渠道各抽样打开原页，同时核对最终 URL 与页面内的岗位编号。跳到 `/jobs/404` 即使返回 HTTP 200 也按失效入口处理。详情可读和申请状态分别判断。

### 全库重复记录检查

每次打包都会扫描符合收录条件的单岗详情，在 `preview.json` 的 `quality` 中记录结果。相同详情链接且公司一致，或同一招聘平台的详情岗位 UUID 一致，并且标题、城市、发布日期、招聘类型、截止日、届别及学历均一致时，保留一条。优先保留近期仍观察到、启用且来自官方的入口。同一岗位身份下的字段冲突按字段计数，保留供复核。带职位编号且标题、城市和发布日期一致的跨来源记录，以及无编号但公司和这些字段一致的记录，若缺少相同详情身份，则按来源对列为候选。公告和项目列表可能对应多个岗位。

已通过浏览器确认会离开岗位详情的旧入口，按来源及 URL 路径登记在 `quality.py`。昆仑芯旧站的品牌详情页含有载入即跳到百度招聘首页的脚本，旧版和品牌版详情路径均从目录移出。独立的昆仑芯招聘站 `kunlunxin1.zhiye.com` 继续按原规则收录。处理新来源时，抽查浏览器加载脚本后的最终页面、岗位标题和申请入口，再决定是否添加路径规则。日常构建执行离线检查。

### 首版公开包

公开包格式为 v2，岗位表只包含公司、岗位名称、城市、招聘类型、发布日期、截止日、最近观测日期及原始招聘链接。日期按北京时间计。内部预览仍为 v1，用于审核来源、去重和判断岗位状态。公开包收录仍在来源列表里且未明确过期的校招与实习单岗记录。

从内部候选包生成公开候选包及清单：

```sh
python3 public_catalog.py out/<内部候选目录> out/<公开候选目录>
python3 release_manifest.py out/<公开候选目录> --repo ptjworks/resume-jobs-data
```

生成清单时复核压缩包摘要、SQLite 表和列。定时预览成功后会自动运行 **Release catalog candidate**。公开下载校验成功后，工作流将 Release 标为 Latest，再通知官网仓库 `ptjworks/tools` 更新上线。相同内容复用现有标签。官网已经提供同一份清单时，发布流程跳过通知。

跨仓库通知使用 Actions Secret `JOBS_SITE_DISPATCH_TOKEN`。凭据只需访问 `ptjworks/tools`，仓库权限为 **Actions: Read and write**。通知重试仍失败时，可以重跑发布任务，或者在官网手动运行 **Sync jobs catalog**，两种方式都能复用已发布的包。

手动发布时，在 Actions 打开 **Release catalog candidate**，填入成功的 **Preview catalog** 运行 ID。默认生成草稿，勾选 **Publish after verification** 后才公开发布。授权或续期后，可用同一候选包勾选 **Test or resend website notification even if the manifest is already live**，复用 Release 并测试跨仓库通知。

### 定时预览漏跑补救

独立的 Cloudflare Worker `resume-jobs-watchdog` 在北京时间 12:17 查询上午的 GitHub Actions 运行记录。上午预览缺失或已失败时，Worker 请求一次 `Retry catalog for YYYY-MM-DD`。预览已成功、在排队或正在运行时跳过，已有同日补跑记录时也跳过。补跑成功后走自动发布和官网同步。17:17 的定时预览继续检查上游后到的数据。

Worker Secret `GITHUB_JOBS_RETRY_TOKEN` 需要 `ptjworks/resume-jobs-data` 的 **Actions: Read and write** 权限。Cloudflare Workers 日志记录补跑、跳过和请求失败。校验 Worker 行为可运行 `node --test watchdog/check-schedule.test.mjs`。授权配置完成后，在对应 Cloudflare 账号部署 `watchdog/wrangler.jsonc`。
