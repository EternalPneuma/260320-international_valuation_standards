# Gemini Deep Research 证券评估分析脚本

本项目提供一个可扩展的 Python 脚本，用于调用 Google Gemini Deep Research 模型，对证券评估业务材料进行整合分析，并输出 Markdown 与 JSON 结果。

## 功能特性

- 使用 `uv add` 管理依赖。
- 通过 `.env` 安全加载 `GEMINI_API_KEY`。
- 按逻辑顺序读取以下四份文档作为上下文：
  - `plan.md`
  - `证券评估业务的底层逻辑.md`
  - `关于证券评估业务重大风险的提示与分析.md`
  - `对评估机构风险本质的深度审视.md`
- 支持通过 CLI 或配置文件追加更多上下文文档。
- 保留 `temperature`、`top_p`、`top_k`、`max_output_tokens` 等字段以兼容旧配置；Deep Research Interactions API 当前不会直接使用这些参数。
- 内置限流、网络异常、文件读取失败等错误处理。
- 输出结构化结果到 `outputs/`，并记录日志到 `logs/`。
- 提供 `pytest` 单元测试。

## 依赖安装

在项目根目录执行：

```bash
uv add google-genai python-dotenv markdown pytest
```

## 环境变量配置

1. 复制模板文件：

```bash
cp .env.example .env
```

2. 在 `.env` 中填入你的 Gemini API Key：

```env
GEMINI_API_KEY=your_gemini_api_key_here
```

## 配置文件

项目提供模板 `config.template.json`。复制为你自己的配置文件，例如：

```bash
cp config.template.json config.json
```

配置项说明：

- `request.model_name`: Gemini 模型名称，默认 `deep-research-pro-preview-12-2025`
- `request.temperature`: 采样温度
- `request.top_p`: nucleus sampling 参数
- `request.top_k`: top-k 采样参数
- `request.max_output_tokens`: 最大输出 token 数
- `request.timeout_seconds`: Deep Research 后台任务的总轮询超时时间，默认 `1200` 秒
- `request.max_retries`: 可重试次数
- `context_files`: 基础上下文文档列表
- `output_dir`: 输出目录
- `output_stem`: 输出文件名前缀
- `compliance_notice`: 合规提示语

## 使用方式

基础用法：

```bash
uv run python gemini_securities_research.py \
  --query "结合现有材料，分析证券评估业务中方法选择与重大风险的关系" \
  --config config.json
```

追加更多上下文文档：

```bash
uv run python gemini_securities_research.py \
  --query "请输出证券评估业务的研究报告" \
  --config config.json \
  --extra-context-files additional_notes.md case_summary.md
```

直接覆盖上下文文档列表：

```bash
uv run python gemini_securities_research.py \
  --query "请分析收益法排除的合理边界" \
  --context-files plan.md 证券评估业务的底层逻辑.md
```

## 输出说明

执行后会生成：

- `outputs/deep_research_result.md`: 便于直接阅读的 Markdown 报告
- `outputs/deep_research_result.json`: 结构化结果，包含性能指标与 token 使用信息
- `logs/run_*.log`: API 调用过程日志

## 迁移说明

- `deep-research-pro-preview-12-2025` 已迁移到 Interactions API，不能再通过 `generate_content` 调用。
- 脚本现使用 `from google import genai` 和 `client.interactions.create/get` 轮询完成研究任务。
- Deep Research 属于长任务，默认会以 `background=True` 启动并轮询结果。

## 测试

执行：

```bash
uv run pytest
```

## 合规说明

- 本脚本输出仅用于研究、教学或内部分析，不构成投资建议、定价承诺或执业结论。
- 涉及证券评估结论时，必须由具备资质的专业人员结合准则、底稿与项目事实进行人工复核。
- 脚本应避免将特定买方协同效应直接混入市场价值判断。
- 对外使用前，应补充项目特定事实核查、参数验证与底稿支持。

## 可扩展建议

- 可进一步拆分为 `config.py`、`context_loader.py`、`client.py` 等模块。
- 可新增案例库、法规库、监管问询库作为额外上下文。
- 可接入企业内部审计日志系统或密钥管理系统。
