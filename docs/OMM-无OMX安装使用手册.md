# OMM 无 OMX 安装使用手册

## 1. 适用场景

本文适用于以下情况：

- 只想单独使用 **OMM（oh-my-memory）**
- 不安装、不依赖 **OMX**
- 主要使用 OMM 的本地记忆、查询、审计、单体响应能力
- 希望在源码目录、便携目录或独立 Python 环境中运行 OMM

> 本文不包含 OMX 联动流程，因此不使用 `bridge omx doctor`、`bridge omx sync`、`bridge omx watch` 等命令。

---

## 2. OMM 是什么

OMM（oh-my-memory）是一个可独立运行的记忆运行时系统。在当前目录中的版本信息如下：

- **版本**：`2.1.0`
- **主命令**：`omm`
- **兼容命令**：`omm-debug`
- **默认运行目录**：`runtime_data/`
- **核心存储目录**：`runtime_data/store/`

它可以在没有 OMX 的情况下单独完成：

- 记忆存储和查询
- 运行配置检查
- 审计和治理检查
- fallback 模式下的 agent 响应

---

## 3. 安装方式总览

OMM 在无 OMX 场景下推荐三种使用方式：

1. **源码目录直接启动**：最适合本地开发和长期使用
2. **便携模式启动**：最适合快速体验、不想安装入口命令时使用
3. **wheel 安装**：最适合装入独立 Python 环境或部署到其他环境

---

## 4. 方式 A：源码目录直接启动（推荐）

适合场景：

- 本地开发
- 长期维护
- 希望使用 `.venv/bin/omm` 作为标准入口

### 4.1 进入项目目录

```bash
cd /public/home/leung315/omm-2.1.0
```

### 4.2 执行初始化

```bash
bash scripts/bootstrap.sh
```

该脚本会自动完成以下动作：

- 创建虚拟环境 `.venv`
- 以可编辑模式安装当前 OMM 包
- 创建 `runtime_data/` 目录结构
- 创建 `config/omm.env`
- 初始化 `runtime_data/store/` 下的核心 JSONL 文件

### 4.3 查看当前配置

```bash
.venv/bin/omm --env-file config/omm.env memory settings
```

### 4.4 进行运行健康检查

```bash
.venv/bin/omm --env-file config/omm.env memory doctor
```

### 4.5 执行一次查询测试

```bash
.venv/bin/omm --env-file config/omm.env memory query --user-id default --query "remembered facts"
```

### 4.6 执行一次审计检查

```bash
.venv/bin/omm --env-file config/omm.env audit doctor --include-snapshot
```

---

## 5. 方式 B：便携模式启动

适合场景：

- 不想依赖安装后的 `omm` 命令
- 希望直接从源码目录运行
- 想快速验证当前包是否可用

### 5.1 初始化便携运行目录

```bash
cd /public/home/leung315/omm-2.1.0
bash scripts/bootstrap_portable.sh
```

### 5.2 使用便携入口运行命令

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory settings
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
bash scripts/portable-omm.sh --env-file config/omm.env memory query --user-id default --query "remembered facts"
```

### 5.3 执行审计检查

```bash
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot
```

### 5.4 查看规则状态

```bash
bash scripts/portable-omm.sh --env-file config/omm.env audit rules show --limit 5
```

> 便携模式是无 OMX 场景下最轻量、最直接的用法。

---

## 6. 方式 C：wheel 安装

适合场景：

- 想把 OMM 安装到独立 Python 环境
- 不想依赖源码目录里的 `.venv`
- 需要迁移到其他机器或其他项目环境中使用

当前可用安装包位于：

```bash
/public/home/leung315/omm-2.1.0/dist/omm-2.1.0-py3-none-any.whl
```

### 6.1 创建虚拟环境并安装

```bash
cd /public/home/leung315/omm-2.1.0
python3 -m venv venv
source venv/bin/activate
pip install dist/omm-2.1.0-py3-none-any.whl
```

### 6.2 手动准备运行目录

```bash
mkdir -p runtime_data/store
touch runtime_data/store/turns.jsonl
touch runtime_data/store/facts.jsonl
touch runtime_data/store/rules.jsonl
touch runtime_data/store/artifacts.jsonl
```

### 6.3 运行健康检查

```bash
omm --runtime-root ./runtime_data memory doctor
```

> wheel 安装方式不会像 `bootstrap.sh` 那样自动铺好全部目录，所以需要手动准备 `runtime_data/store/`。

---

## 7. 配置文件说明

配置模板文件：

```bash
config/omm.env.example
```

正式使用时建议复制为：

```bash
cp config/omm.env.example config/omm.env
```

配置样例中的关键项如下：

```bash
OMM_MEMORY_ROOT=./runtime_data
OMM_PROFILE=memory_only
OMM_RUNTIME_MODE=governance_plus_local_engine
```

### 7.1 无 OMX 场景下的建议

建议保持默认配置，重点如下：

- 使用本地 `runtime_data/` 作为运行根目录
- 保持本地记忆和本地检索能力开启
- 不启用 OMX bridge 同步链路
- host backend 可以暂时不配置

---

## 8. 最短可用流程

如果你只想最快把 OMM 跑起来，推荐直接使用以下命令：

```bash
cd /public/home/leung315/omm-2.1.0
bash scripts/bootstrap_portable.sh
bash scripts/portable-omm.sh --env-file config/omm.env memory settings
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
bash scripts/portable-omm.sh --env-file config/omm.env memory query --user-id default --query "remembered facts"
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot
bash scripts/portable-omm.sh --env-file config/omm.env agent respond --user-id default --query "hello"
```

---

## 9. 常用命令手册

## 9.1 memory 模块

### 查看生效配置

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory settings
```

### 检查记忆运行状态

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor
```

### 查询记忆

```bash
bash scripts/portable-omm.sh --env-file config/omm.env memory query --user-id default --query "remembered facts"
```

---

## 9.2 audit 模块

### 审计运行状态

```bash
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot
```

### 查看规则审查状态

```bash
bash scripts/portable-omm.sh --env-file config/omm.env audit rules show --limit 5
```

---

## 9.3 agent 模块

### 查看技能注册表

```bash
bash scripts/portable-omm.sh --env-file config/omm.env agent skills list
```

### 检查 MCP 注册表

```bash
bash scripts/portable-omm.sh --env-file config/omm.env agent mcp doctor
```

### 生成一次响应

```bash
bash scripts/portable-omm.sh --env-file config/omm.env agent respond --user-id default --query "hello"
```

### 查看 session 子命令帮助

```bash
bash scripts/portable-omm.sh agent session --help
```

---

## 10. 无 OMX 模式下的重要说明

## 10.1 不要使用 bridge omx 命令

以下命令是为 OMX/Codex 同步设计的：

```bash
omm bridge omx doctor
omm bridge omx sync
omm bridge omx watch
```

如果当前环境不安装 OMX，这部分可以直接跳过。

---

## 10.2 `agent doctor` 可能显示 host backend 未配置

在无 OMX、无宿主后端配置的情况下，执行：

```bash
bash scripts/portable-omm.sh agent doctor
```

可能返回：

- `skills_registry: ok`
- `mcp_registry: ok`
- `host_backend: false`

这通常表示：

- OMM 自身运行正常
- skills / MCP 注册表可见
- 但没有启用外部宿主后端

### 这会影响什么？

不会影响以下核心功能：

- `memory settings`
- `memory doctor`
- `memory query`
- `audit doctor`

对 `agent respond` 的影响是：

- 可以运行
- 但通常走 **fallback** 路径，而不是完整 host backend 路径

---

## 10.3 建议先把 OMM 当作本地记忆系统使用

如果你的目标是：

- 本地记忆存储
- 查询上下文
- 规则与审计检查
- 基础响应生成

那么完全不需要 OMX。

---

## 11. 目录结构说明

```text
omm-2.1.0/
├─ src/omm/
├─ scripts/
├─ config/
├─ runtime_data/
│  ├─ store/
│  ├─ memory/
│  ├─ user_logs/
│  ├─ skills/
│  ├─ mcp/
│  └─ engine/
└─ docs/
```

### 重点目录说明

- `runtime_data/store/`：核心 JSONL 数据存储
- `config/omm.env`：运行配置文件
- `scripts/bootstrap.sh`：标准初始化脚本
- `scripts/bootstrap_portable.sh`：便携初始化脚本
- `scripts/portable-omm.sh`：便携入口，适合无安装入口场景

---

## 12. 常见问题

### Q1：不装 OMX，OMM 能不能单独用？

可以，且这是 OMM 2.1 的支持场景之一。

### Q2：无 OMX 时推荐哪种方式？

推荐优先级：

1. `bootstrap.sh`：适合长期使用
2. `bootstrap_portable.sh + portable-omm.sh`：适合快速使用
3. wheel 安装：适合部署或隔离环境

### Q3：无 OMX 时先不要碰哪些命令？

先不要用：

```bash
bridge omx doctor
bridge omx sync
bridge omx watch
```

### Q4：无 OMX 时最常用哪几条命令？

```bash
memory settings
memory doctor
memory query
audit doctor --include-snapshot
agent respond
```

---

## 13. 一份可以直接复制执行的快速上手版

```bash
cd /public/home/leung315/omm-2.1.0

# 1) 初始化
bash scripts/bootstrap_portable.sh

# 2) 查看配置
bash scripts/portable-omm.sh --env-file config/omm.env memory settings

# 3) 健康检查
bash scripts/portable-omm.sh --env-file config/omm.env memory doctor

# 4) 查询记忆
bash scripts/portable-omm.sh --env-file config/omm.env memory query --user-id default --query "remembered facts"

# 5) 审计检查
bash scripts/portable-omm.sh --env-file config/omm.env audit doctor --include-snapshot

# 6) 生成一次响应
bash scripts/portable-omm.sh --env-file config/omm.env agent respond --user-id default --query "hello"
```

---

## 14. 参考文档

本文主要依据当前本地 OMM 目录中的以下资料整理：

- `omm-2.1.0/README.md`
- `omm-2.1.0/docs/quickstart.md`
- `omm-2.1.0/docs/usage.md`
- `omm-2.1.0/docs/operator-quickstart.md`
- `omm-2.1.0/docs/portable-bundle.md`
- `omm-2.1.0/docs/package-layout.md`
- `omm-2.1.0/config/omm.env.example`
- `omm-2.1.0/scripts/bootstrap.sh`
- `omm-2.1.0/scripts/bootstrap_portable.sh`
- `omm-2.1.0/scripts/portable-omm.sh`

---

## 15. 总结

无 OMX 场景下，OMM 完全可以作为一个独立系统使用。最推荐的方式是：

- 想稳定长期用：`bootstrap.sh`
- 想快速直接用：`bootstrap_portable.sh + portable-omm.sh`
- 想集成到独立环境：wheel 安装

对大多数用户来说，只要掌握下面五条命令，就已经足够：

```bash
memory settings
memory doctor
memory query
audit doctor --include-snapshot
agent respond
```

如果后续你需要，再可以逐步扩展到：

- skills 注册
- MCP 注册
- host backend 配置
- 与外部系统联动
