# InternPilot

**A local-first internship tracker for the 2027 US recruiting cycle.** Rank openings, inspect skill gaps, and reconcile application emails against a SQLite timeline. The applicant reviews materials and submits the final form.

[中文使用指南](#快速体验) · [English guide](docs/EN.md) · [Job sources](docs/SOURCES.md)

![InternPilot dashboard with fictional applications](docs/dashboard.png)

## 从职位描述到面试邀请

同一份实习可能出现在多个网站。一封只写了公司名的邮件，也可能对应三条申请。InternPilot 分开处理两个问题：这份工作是否值得申请，以及申请进度是否有足够证据更新。

| 环节 | 系统做什么 | 用户判断什么 |
| --- | --- | --- |
| 岗位发现 | 规范化链接，按来源编号和链接去重，标记疑似重复 | 相似岗位是否属于同一招聘编号 |
| 匹配评分 | 展示技能、经历、专业学历、时间、行业和地点六项分数 | 核对硬性资格与工作许可，分数不代表录取概率 |
| 材料准备 | 按已有技能调整要点排序，生成 Word 草稿并保留版本 | 检查每项经历并亲自提交 |
| 回执处理 | 匹配公司、岗位和日期，保留变更历史 | 多个候选或状态冲突时确认归属 |

## 快速体验

使用 Python 3.11 或 3.12，在全新目录运行以下命令。首次安装需要联网。演示使用 6 个虚构岗位，无需邮箱、密钥或真实简历。

~~~bash
python -m venv .venv
# Windows PowerShell 使用 .venv\Scripts\Activate.ps1
source .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
python -m streamlit run app.py --server.address 127.0.0.1
~~~

打开「进度看板」查看待测评和待面试记录。进入「岗位发现」，选择 Pine Metrics，对照 JD 查看 Python、SQL 和缺失的 Tableau，再检查生成的简历有没有添加未经证实的技能。示例链接不会指向真实雇主。

**个人使用**请另解压一份，跳过 demo.py。将 profile.example.json 复制为 private/profile.json（先创建 private 目录），替换全部示例字段。公开版读取结构化资料，不自动读取私人 PDF。Windows 可双击 Start.cmd。请勿覆盖旧版私人目录或将演示库混入真实记录。

## 数据流与边界

~~~mermaid
flowchart LR
  A[Job feeds / manual entry] --> B[Normalize and deduplicate]
  B --> C[Score and flag constraints]
  C --> D[(Local SQLite)]
  E[Optional email import] --> F{Unique and consistent?}
  F -->|Uncertain| G[Human review]
  G --> D
  F -->|Confirmed or opted in| D
  D --> H[Streamlit dashboard / Excel]
  D --> I[Versioned DOCX drafts]
~~~

本地规则针对美国 2027 年数据类实习和英文材料设计。无需外部大模型。同步岗位、连接邮箱或打开雇主页面会访问外部服务。数据库及导出文件可能含明文个人信息，请勿公开部署或提交 private、备份和导出材料。可选的 Windows、Outlook 和 Edge 集成见[连接指南](docs/CONNECT.md)。

## 验证

在未配置个人资料的干净副本中运行。浏览器测试使用系统 Chromium，缺失时部分测试可能跳过。

~~~bash
python -m unittest discover -s tests -v
~~~

从 [去重与导出](tests/test_engine.py)、[回执匹配](tests/test_live.py) 和 [表单保护](tests/test_assist.py) 查看边界案例。
