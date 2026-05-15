# OMM 有 OMX 安装使用手册

## 1. 适用场景

本文适用于以下情况：

- 你已经安装或准备安装 **OMX（oh-my-codex）**
- 你希望 **OMM（oh-my-memory）** 与 OMX/Codex 会话联动
- 你希望把 Codex/OMX 的历史对话轮次同步进 OMM
- 你希望在保留 OMX 工作流的同时，使用 OMM 做记忆、日志、审计与归档

本文重点介绍：

- OMX 的基本安装/检查
- OMM 的初始化
- OMM 与 OMX 的桥接方式
- 常用联动命令

---

## 2. 这套组合里谁负责什么

可以把它理解成两层：

### OMX 负责

- 会话运行
- agent 编排
- hooks / skills / team / HUD / runtime workflow
- 产出 Codex 会话记录

### OMM 负责

- 记忆存储
- 日志沉淀
- 审计与治理
- 从 Codex/OMX 会话中抽取并写入长期存储

一句话理解：

- **OMX 是执行层**
- **OMM 是记忆层**

---

## 3. 本机已验证的环境情况

当前机器上我已确认：

- `omx` 已安装
- `omm` 已安装
- Codex 会话目录存在：`~/.codex/sessions`

已实际验证通过：

```bash
omx --help
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx doctor --sessions-root ~/.codex/sessions
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions --limit 1
```

其中 `bridge omx sync` 已成功把 1 条 Codex 会话轮次写入：

- `runtime_data/memory/...`
- `runtime_data/user_logs/...`

---

## 4. 安装顺序建议

推荐顺序：

1. 安装 OMX
2. 安装/初始化 OMM
3. 用 OMM 检查桥接环境
4. 执行 `bridge omx sync`
5. 需要持续同步时再执行 `bridge omx watch`

---

## 5. 第一步：安装并检查 OMX

### 5.1 安装 OMX

如果你还没有安装 OMX，通常先执行：

```bash
omx setup
```

### 5.2 检查 OMX

```bash
omx doctor
```

### 5.3 查看 OMX 可用命令

```bash
omx --help
```

常见命令包括：

- `omx setup`
- `omx doctor`
- `omx explore`
- `omx team`
- `omx ralph`
- `omx session`
- `omx trace`

---

## 6. 第二步：安装或初始化 OMM

如果你使用源码目录，推荐：

```bash
cd /public/home/leung315/omm-2.1.0
bash scripts/bootstrap.sh
```

或者使用便携模式：

```bash
cd /public/home/leung315/omm-2.1.0
bash scripts/bootstrap_portable.sh
```

---

## 7. 第三步：检查 OMM 本身是否可用

### 7.1 查看配置

```bash
cd /public/home/leung315/omm-2.1.0
bash scripts/portable-omm.sh --env-file config/omm.env memory settings
```

### 7.2 记忆健康检查

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
```

### 7.3 审计健康检查

```bash
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot
```

---

## 8. 第四步：检查 OMM ↔ OMX 桥接环境

### 8.1 桥接健康检查

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx doctor --sessions-root ~/.codex/sessions
```

这个命令会检查：

- `~/.codex/sessions` 是否存在
- 是否能看到 Codex 会话文件
- OMM 的桥接 cursor 文件是否存在
- 当前 cursor 状态是否正常

如果正常，你会看到类似：

- `sessions_root_exists: true`
- `session_file_count > 0`
- `_omm.command = bridge.omx.doctor`
- `_omm.ok = true`

---

## 9. 第五步：执行一次 OMX 会话同步

### 9.1 同步已存在会话

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions
```

### 9.2 只先试同步 1 条

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions --limit 1
```

这个命令会：

- 扫描 `~/.codex/sessions/**/*.jsonl`
- 解析完成态的 Codex turn
- 写入 OMM 的：
  - `runtime_data/memory/`
  - `runtime_data/user_logs/`
  - `runtime_data/store/`
- 更新 cursor：
  - `runtime_data/engine/omx_sync_state.json`

### 9.3 我本机实测结果

已验证成功同步 1 条，返回内容显示：

- `ingested_count: 1`
- `written_paths` 包含：
  - `runtime_data/memory/2026-04-21.md`
  - `runtime_data/user_logs/2026-04-21.md`

---

## 10. 第六步：持续监听 OMX 会话

如果你希望 OMM 持续监听新的 Codex/OMX 会话轮次，可以使用：

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx watch --sessions-root ~/.codex/sessions
```

也可以限制轮询次数：

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx watch \
  --sessions-root ~/.codex/sessions \
  --interval-seconds 3 \
  --max-iterations 10
```

适合场景：

- 你正在持续使用 OMX
- 希望 OMM 自动吃进新完成的会话轮次

---

## 11. 常用联动命令清单

## 11.1 OMX 侧

```bash
omx setup
omx doctor
omx --help
```

## 11.2 OMM 基础侧

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory settings
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot
```

## 11.3 OMM ↔ OMX 桥接侧

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx doctor --sessions-root ~/.codex/sessions
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx watch --sessions-root ~/.codex/sessions
```

---

## 12. 目录结构你需要重点看哪里

### OMX 侧

```text
~/.codex/sessions/
```

这里存 Codex/OMX 运行产生的会话 JSONL。

### OMM 侧

```text
runtime_data/
├─ memory/
├─ user_logs/
├─ store/
└─ engine/
```

重点：

- `runtime_data/memory/`：每日记忆沉淀
- `runtime_data/user_logs/`：面向用户/操作者的日志
- `runtime_data/store/`：结构化 canonical store
- `runtime_data/engine/omx_sync_state.json`：OMX 同步 cursor

---

## 13. 推荐的日常使用流

如果你已经在用 OMX，建议每天就按这个流程：

### 启动前

```bash
omx doctor
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx doctor --sessions-root ~/.codex/sessions
```

### 使用 OMX 工作

```bash
omx
```

或其他 OMX 工作流命令。

### 工作后一键同步

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions
```

### 定期检查 OMM 状态

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot
```

---

## 14. 常见问题

### Q1：OMX 和 OMM 必须同时安装吗？

不是。

- OMM 可以单独使用
- 但如果你要吃进 Codex/OMX 会话，就需要 OMX / Codex 会话文件存在

### Q2：OMX 和 OMM 联动的关键是什么？

关键是：

```text
~/.codex/sessions
```

OMM 会从这里读取会话数据。

### Q3：什么时候用 `sync`，什么时候用 `watch`？

- `sync`：手动批量同步一次
- `watch`：持续监听、循环同步

### Q4：如果 `bridge omx doctor` 通过了，说明什么？

说明至少这几项正常：

- 会话目录存在
- OMM 能读取会话文件
- cursor 状态可用
- 桥接运行环境可工作

### Q5：如果同步后没看到内容怎么办？

先检查：

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx doctor --sessions-root ~/.codex/sessions
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions --limit 1
```

再看：

- `runtime_data/memory/`
- `runtime_data/user_logs/`
- `runtime_data/engine/omx_sync_state.json`

---

## 15. 最短可用流程

如果你只想最快把“OMX + OMM 联动”跑起来：

```bash
# 1) 检查 OMX
omx doctor

# 2) 初始化 OMM
cd /public/home/leung315/omm-2.1.0
bash scripts/bootstrap_portable.sh

# 3) 检查 OMM 基础状态
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor

# 4) 检查 OMX 桥接状态
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx doctor --sessions-root ~/.codex/sessions

# 5) 同步一次 OMX 会话
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions --limit 1
```

---

## 16. 一句话总结

如果是 **有 OMX** 的场景，最推荐的使用方式是：

- 用 OMX 负责会话执行
- 用 OMM 负责会话沉淀
- 每次工作后执行一次：

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx sync --sessions-root ~/.codex/sessions
```

如果你想持续自动吃进新会话，再用：

```bash
bash scripts/portable-omm.sh --env-file config/omm.env bridge omx watch --sessions-root ~/.codex/sessions
```
