# Skills

四个可独立安装的 Agent 技能，涵盖工程诊断、代码知识维护、网络诊断和跨聊天协作。

## 技能目录

### Engineering · 代码工作

| 技能 | 用途 | 调用方式 |
| --- | --- | --- |
| [engineering-guardrails · 七层软件工程诊断与落地](skills/engineering/engineering-guardrails/SKILL.md) | 按收益和代价选择工程实践，用反例验证能否发现目标错误 | 可显式调用，也可由 Agent 按任务匹配 |
| [knowledge-with-code · 知识随码](skills/engineering/knowledge-with-code/SKILL.md) | 建立或增量维护组件知识，保存约束、设计取舍、变更和验证依据 | 显式调用 |

### Networking · 网络诊断

| 技能 | 用途 | 调用方式 |
| --- | --- | --- |
| [clash-node-check · Clash 节点实测](skills/networking/clash-node-check/SKILL.md) | 在 macOS 上用独立 Mihomo 实例逐节点测试下载速度、ChatGPT Dot 和 WebSocket 可达性 | 显式调用 |

### Productivity · 通用协作

| 技能 | 用途 | 调用方式 |
| --- | --- | --- |
| [non-code-collaboration · 持续协作](skills/productivity/non-code-collaboration/SKILL.md) | 用当前状态、重要决策和独立成果，持续推进写作、研究、方案探索与生活事务 | 可显式调用，也可由 Agent 按任务匹配 |

## 目录结构

```text
skills/
├── engineering/
│   ├── README.md
│   ├── engineering-guardrails/
│   │   ├── SKILL.md
│   │   ├── agents/openai.yaml
│   │   └── references/
│   └── knowledge-with-code/
│       ├── SKILL.md
│       ├── agents/
│       │   └── openai.yaml
│       └── references/
│           └── examples.md
├── networking/
│   ├── README.md
│   └── clash-node-check/
│       ├── SKILL.md
│       ├── agents/openai.yaml
│       └── scripts/probe.py
└── productivity/
    ├── README.md
    └── non-code-collaboration/
        ├── SKILL.md
        └── assets/
            └── project/
                ├── AGENTS.md
                ├── 当前状态.md
                └── 决策记录.md
```

分类目录用于仓库导航，单个技能目录是安装和维护的单位。每个技能都包含自己的说明、示例或模板，可单独复制使用。

## 使用

安装时，将所需技能的整个目录放入目标 Agent 支持的技能目录，保留文件结构。以使用 `~/.agents/skills/` 的环境为例，安装后的入口为 `~/.agents/skills/<技能名>/SKILL.md`。已有同名技能时，先比较差异，再按需更新。

在支持 `$skill-name` 的环境中，可以这样调用：

```text
$engineering-guardrails 对当前项目做七层诊断，按收益和代价排序，先只出方案。
$knowledge-with-code 为指定组件建立知识文档，沿用项目现有约定。
$knowledge-with-code 根据本轮已确认的变化，更新这个组件的知识文档。
$clash-node-check 只预览待测节点和预计下载量，不运行测速。
$non-code-collaboration 继续这个事项，先读取当前状态，再讨论尚未确定的问题。
```

知识随码和 Clash 节点实测在 Codex 中保留仅显式调用的配置。持续协作适用于需要跨聊天接续的任务；首次调用不代表授权创建工作区或记录内容，写入条件见技能正文。

`references/` 和 `assets/` 从对应技能目录定位；实际项目、事项和成果的位置由用户指定。仓库中的示例是虚构场景，事项模板尚未填写。

## 维护

修改约定见 [AGENTS.md](AGENTS.md)。技能独立维护，支持文件随技能一起移动；更新名称、用途或调用方式时，同步更新本页和分类索引。

分类和组织方式参考 [mattpocock/skills](https://github.com/mattpocock/skills)。
