# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 语言要求

**所有回复均使用简体中文。**

---

## 项目概述

本项目是上海财经大学《中外资产评估准则》课程的课程作业文件夹。

**核心作业题目**（见 `refs/request/requests.md`）：评估方法的选用有适用前提，与老师所说"没有条件的应当创造条件来适应"是否矛盾？请结合相关法规准则、三篇指定辅读材料和中国市场案例进行分析。

**待完成成果**（三件）：
1. **研究大纲**（outline）
2. **研究报告**（research report）
3. **演示幻灯片**（slide）

---

## 项目结构

```
refs/
  request/requests.md       # 作业题目原文
  class/                    # 课件 PDF（5 份）
  wechat/                   # 三篇指定辅读材料（Markdown）
    1.证券评估业务的底层逻辑.md
    2.关于证券评估业务重大风险的提示与分析.md   ← 重点
    3.对评估机构风险本质的深度审视.md
plan.md                     # 研究框架、核心论点、写作提纲（研究起点）
deepresearch.md             # Deep Research 背景调研结果
drafts/                     # 历次作业草稿（.txt / .tex）
outputs/                    # Gemini API 输出（.md / .json）
gemini_securities_research.py  # Gemini Deep Research 调用脚本
```

---

## 核心论点（见 plan.md）

两种说法并不矛盾：评估方法适用前提是客观存在的，但评估师可以在准则允许范围内通过补充证据、改进参数论证、增加敏感性分析等方式"创造条件"——前提是不突破价值类型、不虚构预测基础、不削弱底稿可验证性。"创造条件"是为价值发现服务，而非迎合委托方预期。

**研究五大层面**：方法选择、预测合理性、底稿支撑、协同效应处理、监管风险。

---

## 规范依据（需在报告中引用）

- 《中华人民共和国资产评估法》
- 《资产评估基本准则》
- 《资产评估执业准则——资产评估方法》
- 《资产评估执业准则——企业价值》
- 证监会/地方证监局/交易所警示函、行政处罚决定书

---

## 技术环境（Python 脚本）

**包管理**：使用 `uv`，不要用 `pip`。

```bash
# 安装依赖
uv add google-genai python-dotenv markdown pytest

# 运行主脚本
uv run python gemini_securities_research.py \
  --query "问题描述" \
  --config config.json

# 运行测试
uv run pytest
```

**环境变量**：在 `.env` 中配置 `GEMINI_API_KEY`（参考 `.env.example`）。

**配置文件**：`config.json`（从 `config.template.json` 复制）。关键字段：
- `model_name`: `deep-research-pro-preview-12-2025`（使用 Interactions API 轮询，非 `generate_content`）
- `timeout_seconds`: 默认 1200 秒（Deep Research 属长任务）
- `context_files`: 传入脚本的上下文文档列表

**输出**：`outputs/deep_research_result.md`（报告）和 `outputs/deep_research_result.json`（结构化数据）。

---

## 成果制作指引

### 大纲
严格遵循 `plan.md` 中的写作提纲（七节结构），标注每节对应的规范依据和文献来源。

### 研究报告
- 以第二篇辅读材料（重大风险）为主轴
- 案例分析按模板：评估对象→所用方法→未用方法及理由→监管质疑点→准则问题→个人评论
- 案例应涵盖：收益法被质疑、市场法可比性被质疑、预测/底稿问题三类

### 幻灯片
聚焦核心论点、规范主线（四条）、案例图示、结论对比，避免大段文字。

---

## 合规说明

脚本输出仅用于研究与教学，不构成投资建议。涉及证券评估结论时须由具备资质的专业人员复核。
