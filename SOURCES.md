# 配置职位来源

第一次同步会读取所选公司当前公开的职位。以后每天同步时，系统按**本机首次发现**识别新增。招聘方可能沿用旧岗位编号，所以岗位的原始发布日期可能早于本次招聘季。请打开原文核对实习时间、截止日期和申请资格。

## 公司招聘网站

预设公司为 Databricks、Robinhood、Zoox 和 Ramp。系统按公司请求招聘方公开职位板，覆盖范围取决于你启用的公司。每家公司使用一个招聘页标识（slug）。先从公司官网进入招聘页，确认招聘方和平台，再按下表添加。标识保留原有大小写。只输入标识，不输入整条网址、访问令牌或密码。

| 接口 | 招聘页示例 | 标识 | 日期来源 |
| --- | --- | --- | --- |
| [Greenhouse Job Board API](https://developers.greenhouse.io/job-board.html) | `job-boards.greenhouse.io/databricks` | `databricks` | 首次发布 |
| [Lever Postings API](https://github.com/lever/postings-api) | `jobs.lever.co/zoox` | `zoox` | 记录创建日期（UTC） |
| [Ashby Job Postings API](https://developers.ashbyhq.com/docs/public-job-posting-api) | `jobs.ashbyhq.com/ramp` | `ramp` | 发布时间 |

只使用列出的公共接口。一个职位板每轮请求一次，拒绝跳转，不尝试登录，不重试访问受限的请求。部分公司使用自建域名、地区站点或其他招聘系统，此时可自行查看官网并手动录入。公司也可能更换招聘系统或停用职位板。出现 HTTP 401、403、429 或验证码时，暂停对应来源，按官网说明检查访问权限和频率。

## LinkedIn、Handshake 和 Indeed

这三类来源通过你订阅的**职位提醒邮件**获取。程序不会操作三家平台的账号、会话或搜索页，也不会自动打开邮件中的链接。提醒能覆盖的职位和送达时间由平台决定。首次使用时需要在相应平台中登录并开启提醒。

1. 分别访问 [LinkedIn Jobs](https://www.linkedin.com/jobs/)、[Handshake](https://app.joinhandshake.com/) 和 [Indeed](https://www.indeed.com/)。Handshake 可能需要学校账号。
2. 地点选 United States，职位类型选 Internship。可以分别搜索 `Data Science Intern`、`Data Analyst Intern`、`Data Analytics Intern`、`Data Processing Intern`、`Data Engineer Intern`、`Business Intelligence Intern` 和 `Research Analyst Intern`。增加 `Summer 2027` 可缩小范围，也可保留一组不带年份的搜索，以免漏掉只在正文写明时间的岗位。
3. 保存搜索或开启职位提醒，选择邮件通知。若平台支持频率设置，选每日。检查实际收到的首封邮件。
4. 将原邮件按下面任一方式导入。邮件摘要通常缺少完整岗位说明，需到官网核对公司、地点、专业和工作许可要求，再补全职位描述。

### 方式一　使用原始邮件文件

在邮箱的邮件菜单选择下载原始邮件，保存为 `.eml`，使用系统的邮件导入功能。网页另存为 HTML、转发截图、改名后的 Outlook `.msg` 文件无法代替原邮件。程序解析文本和 HTML 正文，不加载图片或附件。单封上限为 2 MiB。

### 方式二　按日只读同步专用邮箱文件夹

仅当服务商、学校或雇主允许第三方 IMAP 访问，且支持应用专用密码时启用。若必须用 OAuth、单点登录或安全验证，请使用文件导入。不要关闭双重验证或降低邮箱安全设置。

1. 在邮箱中创建 `InternPilot` 文件夹或可通过 IMAP 看到的标签。将已确认来源的职位提醒通过邮件规则放入该目录。建议使用独立的提醒邮箱。应用密码可能有权访问邮箱其他内容，程序仅选择此专用文件夹。
2. 在 Windows 当前用户的环境中配置下表变量。没有设置主机时，本功能关闭。请勿将凭证写入代码、启动脚本、截图、Excel 或聊天。

| 环境变量 | 值 |
| --- | --- |
| `INTERNPILOT_IMAP_HOST` | 允许 `imap.gmail.com`、`imap.mail.yahoo.com`、`imap.mail.me.com`、`outlook.office365.com`。能否登录取决于服务商及组织政策 |
| `INTERNPILOT_IMAP_USER` | 邮箱的 IMAP 登录用户名 |
| `INTERNPILOT_IMAP_PASSWORD` | 仅用于本工具、可撤销的应用专用密码 |
| `INTERNPILOT_IMAP_FOLDER` | 默认 `InternPilot`。只接受 1–64 个英文字母、数字、连字符或下划线，拒绝 INBOX 等通用文件夹 |

3. 重新启动程序并同步一次。程序使用 TLS 端口 993，按只读模式打开文件夹，通过 `BODY.PEEK` 下载正文，不更改已读状态，不发送、转发或删除邮件。每次查询从七天前至今收到的最新 100 封邮件。超过上限的旧邮件可另行导入。
4. 若使用 Windows 计划任务，任务账户也需能访问这些环境变量。用户级持久环境变量对同一用户的其他进程可见，且可能以明文存储。只想临时试用时可用下面的 PowerShell 方式，退出该窗口后本次设置失效。停用时清除变量，并在邮箱服务商处撤销应用密码。

在项目根目录运行下面的临时测试。示例假定使用 Gmail。程序只输出识别的岗位数。

```powershell
$env:INTERNPILOT_IMAP_HOST = 'imap.gmail.com'
$credential = Get-Credential -Message '请输入邮箱地址和应用专用密码'
if ($null -ne $credential) {
    $env:INTERNPILOT_IMAP_USER = $credential.UserName
    $env:INTERNPILOT_IMAP_PASSWORD = $credential.GetNetworkCredential().Password
    try {
        py -3 -c "from pilot.sources import fetch_mail; print(len(fetch_mail()))"
    } finally {
        Remove-Item Env:INTERNPILOT_IMAP_PASSWORD
        Remove-Variable credential
    }
}
```

## 邮件识别边界

系统提取含稳定岗位编号的 HTTPS 链接，例如 LinkedIn 的 `/jobs/view/…`、Handshake 的 `/stu/jobs/…`、Indeed 的 `jk` 或 `vjk` 参数。程序用岗位编号重建平台链接并去掉跟踪参数。公司、地点从标题附近的文字提取，需要核对。邮件日期不能作为发布日期，职位描述留空，避免把广告或另一条职位的要求误当成当前岗位的要求。

仅有跳转短链、动态内容、图片、缺少标题或模板改变时，可能无法识别部分或全部职位。一封邮件出现多条职位时，请比对原邮件，手动补录未识别条目。如果已经收到提醒而同步没有结果，请先检查 IMAP 文件夹和过滤规则，再尝试直接导入原邮件。对任何陌生职位，先确认招聘方的官网和申请域名。
