# StudyAgent 阿里云部署记录

## 1. 访问地址

- **在线演示：<http://121.43.32.48:8002>**
- 服务器：阿里云 ECS，公网 IP `121.43.32.48`
- 端口分配：8000 实验一 StudyTask；8001 实验二 CampusEvent；**8002 实验三 StudyAgent**
- 安全组：入方向 TCP 8002 已放行

## 2. 服务器布局

| 项 | 值 |
|---|---|
| 运行目录 | `/opt/studyagent` |
| Python | 3.10.12（venv：`/opt/studyagent/.venv`） |
| WSGI | gunicorn 2 workers / 4 threads，监听 `0.0.0.0:8002` |
| 服务名 | `studyagent.service`（systemd，enabled + active） |
| 数据库 | `/opt/studyagent/data/studyagent.db` |
| 环境文件 | `/opt/studyagent/.env`，权限 600，不进入 Git |
| 业务基准日 | 2026-11-06 |

## 3. 部署命令（可复现）

```bash
# 本地打包（不含 .env / .venv / 运行库）
git archive --format=tar.gz -o /tmp/studyagent.tar.gz HEAD

# 上传并解压
scp -i ~/.ssh/studyagent_deploy /tmp/studyagent.tar.gz root@121.43.32.48:/tmp/
ssh -i ~/.ssh/studyagent_deploy root@121.43.32.48 \
  'mkdir -p /opt/studyagent && tar -xzf /tmp/studyagent.tar.gz -C /opt/studyagent'

# 安装依赖（阿里云镜像）
ssh root@121.43.32.48 '
  cd /opt/studyagent &&
  python3 -m venv .venv &&
  .venv/bin/pip install -i https://mirrors.aliyun.com/pypi/simple/ -r requirements-server.txt
'

# 初始化数据库
ssh root@121.43.32.48 'cd /opt/studyagent && .venv/bin/python -m studyagent.seed --reset'
```

## 4. systemd 单元

`/etc/systemd/system/studyagent.service`：

```ini
[Unit]
Description=StudyAgent LLM Tool-Calling Assistant
After=network.target

[Service]
Type=simple
User=root
WorkingDirectory=/opt/studyagent
EnvironmentFile=/opt/studyagent/.env
Environment="PYTHONUNBUFFERED=1"
ExecStart=/opt/studyagent/.venv/bin/gunicorn --workers 2 --threads 4 --timeout 180 --graceful-timeout 30 --bind 0.0.0.0:8002 app:app
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

```bash
systemctl daemon-reload
systemctl enable --now studyagent
systemctl status studyagent
journalctl -u studyagent -f
```

## 5. 云端验证

| 验证 | 结果 |
|---|---|
| `GET /api/health` | 200，`configured=true` |
| `GET /` | HTTP 200 |
| 真实查询 | “查看我的全部待办” → `get_tasks(success)` |
| 多步任务 | 3 条 pending → 确认后任务 ID 6/7/8 |
| 部署后数据 | 已重置为 4 作业、5 待办 |

## 6. 密钥与安全

- `.env` 只在服务器，权限 600；仓库和报告不包含 Key。
- 更换 Key：编辑 `/opt/studyagent/.env`，执行 `systemctl restart studyagent`。
- 公网演示会消耗模型额度，验收结束后可停止服务：`systemctl stop studyagent`。
- 若多人使用，建议在 Nginx 前增加 Basic Auth，或只在校验期间开放 8002。
