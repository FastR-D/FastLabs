# FastLab

FastLab 是运行在个人电脑上的本地 Agent 任务台。用户从网页或飞书提交目标，Codex 或 Claude Planner 只读生成任务计划；确认后，FastLab 把子任务分发给本机 Codex/Claude，在独立 Git Worktree 中按依赖并行执行、合并并验收。

## 快速启动

需要 Python 3.10+ 和 Git。执行代码任务还需安装并登录 Codex CLI 或 Claude CLI。只用科研工作台的本地规则时，无需配置 CLI 或模型服务。

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
mkdir -p .fastlab
cp fastlab.env.example .fastlab/fastlab.env
python server.py
```

打开 [http://127.0.0.1:8787](http://127.0.0.1:8787)，进入“设置”登记仓库，然后创建任务。

Windows、Planner 选择、环境文件和启动参数参考[安装与配置](docs/getting-started.md)。

## 科研工作台

从侧栏打开[科研工作台](http://127.0.0.1:8787/research.html)，按研究问题建立课题。可以直接登记实验、收集文献、分配工作、复核成果并导出日报或周报。使用本地规则时无需模型服务，也无需登记仓库。只有执行代码任务才需要相应的 CLI。

详见[课题面板、Agent 分工与实验回传](docs/research-workspace.md)。

## 基本流程

1. 选择仓库，填写任务目标。
2. Planner 生成子任务、依赖、执行器和验收标准。
3. 用户检查计划，可以直接修改子任务简介、具体要求、执行器和模型，并选择最终验收设置。
4. 确认后，FastLab 并行运行无依赖子任务。
5. 结果合入任务集成分支，通过验收后安全交付到目标目录。

Planner 只负责规划；并发、进程、Worktree、取消、重试、合并和验收由 FastLab 管理。详细操作参考[任务流程](docs/task-workflow.md)。

失败子任务可以把本轮新增要求、执行器和模型一起提交后重试。已完成但现场仍保留的子任务可以“修改并重跑”，带着新增要求改用新会话和新模型；“继续原会话”只发送追加说明，不更换执行器或模型。所有操作只有点击对应确认按钮后才会启动。任务交付清理后应使用“继续修改”。

## 详细文档

- 安装、Windows、Planner 和环境变量参考[安装与配置](docs/getting-started.md)。
- 创建、确认、追加、重试、验收和状态恢复参考[任务流程](docs/task-workflow.md)。
- 多仓库、子目录、Git 初始化、Worktree、交付和清理参考[仓库与 Git](docs/repositories-and-git.md)。
- Claude 命令被拦截和精确权限配置参考[Claude 执行权限](docs/claude-permissions.md)。
- 飞书应用、权限、长连接、白名单和机器人命令参考[飞书机器人配置指南](docs/feishu-bot.md)。
- 常见错误和处理方法参考[常见问题](docs/troubleshooting.md)。
- 托管登录、用户权限和管理员初始化参考[托管账号](docs/accounts.md)。

## 项目边界

FastLab 默认监听 `127.0.0.1`。本机模式提供一份个人工作区，启用托管账号时科研记录按账号隔离。代码任务使用原有的本机 Planner、Worker 和 Verifier。科研 Agent 可定义职责和指令，只能提交文本成果。实验回传工具仅向工作台发送指定组的观测，不负责远程调度。

## 测试

安装项目依赖后，运行完整测试还需要 `python -m pip install -r requirements-fastcas.txt pytest`。

```bash
python -m pytest tests -q
```

运行数据和本机凭证保存在 `.fastlab/`，不要提交。

## 可选 FastCAS 身份关联

在 FastCAS 注册公开的 `device_code` 客户端，允许 `openid profile` scope。在 `.fastlab/fastlab.env` 填入 `FASTLAB_FASTCAS_ISSUER`、`FASTLAB_FASTCAS_CLIENT_ID`，执行 `pip install -r requirements-fastcas.txt` 安装[固定版本的可选 Python SDK](requirements-fastcas.txt)。本机 HTTP 开发服务使用环回 FastCAS 时，还需 `FASTLAB_FASTCAS_ALLOW_LOOPBACK_HTTP=true`。打开“设置 → FastCAS 关联”，核对浏览器和本机显示的设备代码，完成 FastCAS 授权后在本机再次确认身份。

确认关联后，FastLab 在 FastCAS 注册安装记录并同步状态。本机数据库保存安装 ID、关联身份和最近验证时间，管理凭据单独保存在数据目录的 `fastcas-installation.json`。设备令牌不会写入任务或执行器。关联本身不能启动任务、访问仓库或绕过飞书白名单。解除关联会请求撤销中心记录，保留任务和 Worktree。FastCAS 未配置或离线时，本机任务仍可使用。
