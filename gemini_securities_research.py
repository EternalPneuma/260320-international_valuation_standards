#!/usr/bin/env python3
"""证券评估业务 Gemini Deep Research 自动化分析脚本。

功能概览：
1. 环境变量与 API 密钥安全加载（`.env`）。
2. 多文档上下文读取与逻辑拼接。
3. Gemini 模型调用（可配置 temperature、top_p 等参数）。
4. API 限流/网络异常重试机制与日志记录。
5. 响应结构解析与结果导出（Markdown + JSON）。
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import random
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from dotenv import load_dotenv
from markdown import markdown as md_to_html

LOGGER = logging.getLogger("gemini_securities_research")
DEFAULT_POLL_INTERVAL_SECONDS = 10


class ConfigurationError(RuntimeError):
    """配置错误。"""


class FileReadError(RuntimeError):
    """文件读取失败。"""


class ApiCallError(RuntimeError):
    """API 调用失败。"""


@dataclass(slots=True)
class ContextDocument:
    """上下文文档。"""

    path: str
    title: str
    content: str


@dataclass(slots=True)
class RequestConfig:
    """Gemini 请求参数配置。"""

    model_name: str = "deep-research-pro-preview-12-2025"
    temperature: float = 0.2
    top_p: float = 0.95
    top_k: int = 40
    max_output_tokens: int = 8192
    timeout_seconds: int = 1200
    max_retries: int = 5
    retry_base_delay_seconds: float = 2.0
    retry_max_jitter_seconds: float = 0.8


@dataclass(slots=True)
class AppConfig:
    """应用配置。"""

    api_key: str
    request: RequestConfig = field(default_factory=RequestConfig)
    context_files: list[str] = field(default_factory=list)
    output_dir: str = "outputs"
    output_stem: str = "deep_research_result"
    compliance_notice: str = "合规提示：本分析仅用于研究与教学，不构成投资建议或交易决策依据。"


def setup_logging(log_dir: Path) -> Path:
    """初始化控制台 + 文件日志。"""
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / f"run_{datetime.now().strftime('%Y%m%d_%H%M%S')}.log"

    LOGGER.setLevel(logging.INFO)
    LOGGER.handlers.clear()

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s | %(levelname)s | %(name)s | %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    stream_handler = logging.StreamHandler()
    stream_handler.setFormatter(logging.Formatter("%(levelname)s | %(message)s"))

    LOGGER.addHandler(file_handler)
    LOGGER.addHandler(stream_handler)
    return log_file


def load_json_config(config_path: Path | None) -> dict[str, Any]:
    """加载 JSON 配置文件。"""
    if config_path is None:
        return {}
    if not config_path.exists():
        raise ConfigurationError(f"配置文件不存在: {config_path}")
    try:
        return json.loads(config_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigurationError(f"配置文件不是合法 JSON: {config_path}") from exc


def build_app_config(config_data: dict[str, Any], cli_args: argparse.Namespace) -> AppConfig:
    """整合 .env、配置文件和 CLI 参数。"""
    load_dotenv(override=False)

    api_key = (
        cli_args.api_key
        or os.getenv("GEMINI_API_KEY")
        or config_data.get("api_key")
        or ""
    ).strip()
    if not api_key:
        raise ConfigurationError(
            "未找到 API 密钥，请通过 `GEMINI_API_KEY` 环境变量、配置文件或 `--api-key` 传入。"
        )

    req_data = config_data.get("request", {})
    request_cfg = RequestConfig(
        model_name=str(req_data.get("model_name", "deep-research-pro-preview-12-2025")),
        temperature=float(req_data.get("temperature", 0.2)),
        top_p=float(req_data.get("top_p", 0.95)),
        top_k=int(req_data.get("top_k", 40)),
        max_output_tokens=int(req_data.get("max_output_tokens", 8192)),
        timeout_seconds=int(req_data.get("timeout_seconds", 1200)),
        max_retries=int(req_data.get("max_retries", 5)),
        retry_base_delay_seconds=float(req_data.get("retry_base_delay_seconds", 2.0)),
        retry_max_jitter_seconds=float(req_data.get("retry_max_jitter_seconds", 0.8)),
    )

    context_files = (
        cli_args.context_files
        if cli_args.context_files
        else config_data.get(
            "context_files",
            [
                "plan.md",
                "证券评估业务的底层逻辑.md",
                "关于证券评估业务重大风险的提示与分析.md",
                "对评估机构风险本质的深度审视.md",
            ],
        )
    )
    if cli_args.extra_context_files:
        context_files = [*context_files, *cli_args.extra_context_files]

    output_dir = cli_args.output_dir or config_data.get("output_dir", "outputs")
    output_stem = cli_args.output_stem or config_data.get("output_stem", "deep_research_result")
    compliance_notice = str(
        config_data.get(
            "compliance_notice",
            "合规提示：本分析仅用于研究与教学，不构成投资建议或交易决策依据。",
        )
    )

    return AppConfig(
        api_key=api_key,
        request=request_cfg,
        context_files=[str(item) for item in context_files],
        output_dir=str(output_dir),
        output_stem=str(output_stem),
        compliance_notice=compliance_notice,
    )


def read_markdown_file(path: Path) -> str:
    """读取 Markdown 文件并返回内容。"""
    if not path.exists():
        raise FileReadError(f"文件不存在: {path}")
    if not path.is_file():
        raise FileReadError(f"路径不是文件: {path}")
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise FileReadError(f"读取文件失败: {path}") from exc


def load_context_documents(base_dir: Path, file_paths: list[str]) -> list[ContextDocument]:
    """按顺序加载上下文文档。"""
    docs: list[ContextDocument] = []
    for raw_path in file_paths:
        path = (base_dir / raw_path).resolve() if not Path(raw_path).is_absolute() else Path(raw_path)
        content = read_markdown_file(path)
        docs.append(ContextDocument(path=str(path), title=path.name, content=content))
    return docs


def build_prompt(query: str, docs: list[ContextDocument], compliance_notice: str) -> str:
    """拼接完整提示词。"""
    sections = [
        "# 任务说明",
        "你是证券评估领域的 Deep Research 分析助手。",
        "请结合以下材料，输出结构化、可追溯、可执行的专业分析报告。",
        "",
        "## 用户问题",
        query.strip(),
        "",
        "## 输出要求",
        "1. 结论摘要（3-5 条）",
        "2. 方法选择与适用条件分析",
        "3. 关键风险识别与证据要求",
        "4. 合规边界与监管关注点",
        "5. 可执行建议清单（含优先级）",
        "6. 待补充资料清单",
        "7. 明确给出不确定性声明",
        "",
        "## 合规约束",
        compliance_notice,
        "必须避免将输出表述为投资建议；必须强调模型生成内容需人工复核。",
        "",
        "## 背景材料",
    ]

    for idx, doc in enumerate(docs, start=1):
        sections.extend(
            [
                f"### 材料 {idx}: {doc.title}",
                doc.content.strip(),
                "",
            ]
        )
    return "\n".join(sections).strip()


def is_retryable_error(exc: Exception) -> bool:
    """判断是否为可重试异常（限流/网络等）。"""
    name = exc.__class__.__name__.lower()
    msg = str(exc).lower()
    retryable_signals = [
        "resourceexhausted",
        "toomanyrequests",
        "ratelimit",
        "429",
        "deadlineexceeded",
        "serviceunavailable",
        "temporarily unavailable",
        "timeout",
        "connection",
        "network",
        "internal",
        "503",
    ]
    return any(signal in name or signal in msg for signal in retryable_signals)


def run_with_retry(
    request_fn: Callable[[], Any],
    max_retries: int,
    base_delay: float,
    max_jitter: float,
) -> tuple[Any, dict[str, Any]]:
    """执行带退避重试的 API 调用。"""
    total_attempts = 0
    total_sleep = 0.0
    begin = time.perf_counter()
    last_exc: Exception | None = None

    for attempt in range(max_retries + 1):
        total_attempts += 1
        try:
            response = request_fn()
            elapsed = time.perf_counter() - begin
            return response, {
                "attempts": total_attempts,
                "retry_count": attempt,
                "total_sleep_seconds": round(total_sleep, 3),
                "elapsed_seconds": round(elapsed, 3),
            }
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            if attempt >= max_retries or not is_retryable_error(exc):
                break
            sleep_seconds = base_delay * (2**attempt) + random.uniform(0, max_jitter)  # noqa: S311
            total_sleep += sleep_seconds
            LOGGER.warning(
                "API 调用失败（可重试），第 %s 次重试，%.2f 秒后继续。错误：%s",
                attempt + 1,
                sleep_seconds,
                exc,
            )
            time.sleep(sleep_seconds)

    elapsed = time.perf_counter() - begin
    raise ApiCallError(
        f"API 调用失败，共尝试 {total_attempts} 次，耗时 {elapsed:.2f}s，最后错误：{last_exc}"
    ) from last_exc


def call_gemini(prompt: str, config: AppConfig) -> tuple[Any, dict[str, Any]]:
    """调用 Gemini API。"""
    try:
        from google import genai
    except ImportError as exc:
        raise ApiCallError(
            "未安装 `google-genai`，请先执行 `uv add google-genai`。"
        ) from exc
    client = genai.Client(api_key=config.api_key)
    request_cfg = config.request

    LOGGER.info(
        "Deep Research 已切换为 Interactions API，temperature/top_p/top_k/max_output_tokens 当前不会直接传入代理执行。"
    )

    create_response, create_metrics = run_with_retry(
        request_fn=lambda: client.interactions.create(
            input=prompt,
            agent=request_cfg.model_name,
            background=True,
            store=True,
        ),
        max_retries=request_cfg.max_retries,
        base_delay=request_cfg.retry_base_delay_seconds,
        max_jitter=request_cfg.retry_max_jitter_seconds,
    )

    interaction_id = getattr(create_response, "id", None)
    if not interaction_id:
        raise ApiCallError("Interactions API 未返回 interaction id，无法继续轮询结果。")

    poll_count = 0
    total_attempts = int(create_metrics.get("attempts", 0))
    total_sleep = float(create_metrics.get("total_sleep_seconds", 0.0))
    begin = time.perf_counter()
    deadline = begin + request_cfg.timeout_seconds if request_cfg.timeout_seconds > 0 else None
    interaction = create_response

    while True:
        status = str(getattr(interaction, "status", "") or "").lower()
        if status == "completed":
            elapsed = time.perf_counter() - begin
            return interaction, {
                "attempts": total_attempts,
                "poll_count": poll_count,
                "interaction_id": interaction_id,
                "status": status,
                "total_sleep_seconds": round(total_sleep, 3),
                "elapsed_seconds": round(elapsed, 3),
            }
        if status == "failed":
            error = getattr(interaction, "error", None)
            raise ApiCallError(f"Interaction 执行失败：{error or '未知错误'}")
        if status and status not in {"in_progress", "queued", "pending"}:
            raise ApiCallError(f"Interaction 返回未识别状态：{status}")
        if deadline is not None and time.perf_counter() >= deadline:
            raise ApiCallError(
                f"Interaction 轮询超时（>{request_cfg.timeout_seconds}s），id={interaction_id}"
            )

        time.sleep(DEFAULT_POLL_INTERVAL_SECONDS)
        total_sleep += DEFAULT_POLL_INTERVAL_SECONDS
        poll_count += 1

        interaction, poll_metrics = run_with_retry(
            request_fn=lambda: client.interactions.get(id=interaction_id),
            max_retries=request_cfg.max_retries,
            base_delay=request_cfg.retry_base_delay_seconds,
            max_jitter=request_cfg.retry_max_jitter_seconds,
        )
        total_attempts += int(poll_metrics.get("attempts", 0))
        total_sleep += float(poll_metrics.get("total_sleep_seconds", 0.0))


def extract_text_from_response(response: Any) -> str:
    """从 API 响应中提取文本。"""
    direct_text = getattr(response, "text", None)
    if isinstance(direct_text, str) and direct_text.strip():
        return direct_text.strip()

    outputs = getattr(response, "outputs", None) or []
    output_texts: list[str] = []
    for output in outputs:
        text = getattr(output, "text", None)
        if isinstance(text, str) and text.strip():
            output_texts.append(text.strip())
            continue
        content = getattr(output, "content", None)
        parts = getattr(content, "parts", None) if content is not None else None
        if not parts:
            continue
        for part in parts:
            text = getattr(part, "text", None)
            if isinstance(text, str) and text.strip():
                output_texts.append(text.strip())
    if output_texts:
        return "\n\n".join(output_texts).strip()

    candidates = getattr(response, "candidates", None) or []
    parts: list[str] = []
    for candidate in candidates:
        content = getattr(candidate, "content", None)
        content_parts = getattr(content, "parts", None) if content is not None else None
        if not content_parts:
            continue
        for part in content_parts:
            text = getattr(part, "text", None)
            if isinstance(text, str) and text.strip():
                parts.append(text.strip())
    return "\n\n".join(parts).strip()


def parse_response(response: Any, metrics: dict[str, Any], config: AppConfig) -> dict[str, Any]:
    """解析 API 响应为结构化结果。"""
    analysis_markdown = extract_text_from_response(response)
    if not analysis_markdown:
        raise ApiCallError("API 响应中未提取到可用文本，请检查模型可用性或输入内容。")

    usage = getattr(response, "usage_metadata", None) or getattr(response, "usage", None)
    if usage is None:
        outputs = getattr(response, "outputs", None) or []
        if outputs:
            last_output = outputs[-1]
            usage = getattr(last_output, "usage_metadata", None) or getattr(last_output, "usage", None)
    usage_data = {}
    if usage is not None:
        usage_data = {
            "prompt_token_count": getattr(usage, "prompt_token_count", None),
            "candidates_token_count": getattr(usage, "candidates_token_count", None),
            "total_token_count": getattr(usage, "total_token_count", None),
            "thoughts_token_count": getattr(usage, "thoughts_token_count", None),
        }

    return {
        "model_name": config.request.model_name,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "compliance_notice": config.compliance_notice,
        "analysis_markdown": analysis_markdown,
        "analysis_html": md_to_html(analysis_markdown),
        "metrics": metrics,
        "usage": usage_data,
    }


def save_outputs(result: dict[str, Any], output_dir: Path, output_stem: str) -> dict[str, str]:
    """保存 Markdown 与 JSON 输出。"""
    output_dir.mkdir(parents=True, exist_ok=True)
    md_path = output_dir / f"{output_stem}.md"
    json_path = output_dir / f"{output_stem}.json"

    md_content = "\n".join(
        [
            "# Gemini Deep Research 分析结果",
            "",
            f"- 生成模型: `{result['model_name']}`",
            f"- 生成时间(UTC): `{result['generated_at_utc']}`",
            "",
            "## 合规提示",
            result["compliance_notice"],
            "",
            "## 分析正文",
            result["analysis_markdown"].strip(),
            "",
            "## 性能指标",
            "```json",
            json.dumps(
                {
                    "metrics": result.get("metrics", {}),
                    "usage": result.get("usage", {}),
                },
                ensure_ascii=False,
                indent=2,
            ),
            "```",
        ]
    ).strip()

    md_path.write_text(md_content, encoding="utf-8")
    json_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"markdown": str(md_path), "json": str(json_path)}


def parse_args() -> argparse.Namespace:
    """CLI 参数。"""
    parser = argparse.ArgumentParser(description="Gemini Deep Research 证券评估分析脚本")
    parser.add_argument("--query", required=True, help="本次研究问题或任务描述")
    parser.add_argument("--config", help="JSON 配置文件路径")
    parser.add_argument("--api-key", help="可选，直接传入 API Key（不建议）")
    parser.add_argument(
        "--context-files",
        nargs="+",
        help="上下文文档列表（会覆盖配置文件中的 context_files）",
    )
    parser.add_argument(
        "--extra-context-files",
        nargs="+",
        help="附加上下文文档列表（追加到默认或配置的文档后）",
    )
    parser.add_argument("--output-dir", help="输出目录")
    parser.add_argument("--output-stem", help="输出文件名前缀")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_root = Path.cwd()
    log_file = setup_logging(project_root / "logs")

    try:
        config_data = load_json_config(Path(args.config).resolve()) if args.config else {}
        config = build_app_config(config_data, args)
        LOGGER.info("配置加载完成，模型=%s", config.request.model_name)

        docs = load_context_documents(project_root, config.context_files)
        LOGGER.info("成功加载上下文文档 %s 份", len(docs))

        prompt = build_prompt(args.query, docs, config.compliance_notice)
        LOGGER.info("提示词拼接完成，长度=%s 字符", len(prompt))

        response, metrics = call_gemini(prompt, config)
        LOGGER.info(
            "API 调用成功，尝试次数=%s，总耗时=%ss",
            metrics.get("attempts"),
            metrics.get("elapsed_seconds"),
        )

        result = parse_response(response, metrics, config)
        paths = save_outputs(result, project_root / config.output_dir, config.output_stem)

        LOGGER.info("结果已输出：Markdown=%s, JSON=%s", paths["markdown"], paths["json"])
        LOGGER.info("日志文件：%s", log_file)
        return 0
    except (ConfigurationError, FileReadError, ApiCallError) as exc:
        LOGGER.error("执行失败：%s", exc)
        return 2
    except Exception as exc:  # noqa: BLE001
        LOGGER.exception("出现未预期异常：%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
