from __future__ import annotations

import json
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from gemini_securities_research import (  # noqa: E402
    ApiCallError,
    AppConfig,
    ContextDocument,
    FileReadError,
    RequestConfig,
    build_prompt,
    extract_text_from_response,
    is_retryable_error,
    load_context_documents,
    parse_response,
    read_markdown_file,
    run_with_retry,
    save_outputs,
)


def build_config() -> AppConfig:
    return AppConfig(
        api_key="test-key",
        request=RequestConfig(model_name="deep-research-pro-preview-12-2025", max_retries=2),
        context_files=[],
        compliance_notice="仅用于研究，不构成投资建议。",
    )


def test_read_markdown_file_success(tmp_path: Path) -> None:
    file_path = tmp_path / "a.md"
    file_path.write_text("# Title\nbody", encoding="utf-8")

    assert read_markdown_file(file_path) == "# Title\nbody"


def test_read_markdown_file_missing(tmp_path: Path) -> None:
    with pytest.raises(FileReadError):
        read_markdown_file(tmp_path / "missing.md")


def test_load_context_documents_keeps_order(tmp_path: Path) -> None:
    first = tmp_path / "1.md"
    second = tmp_path / "2.md"
    first.write_text("one", encoding="utf-8")
    second.write_text("two", encoding="utf-8")

    docs = load_context_documents(tmp_path, ["1.md", "2.md"])

    assert [doc.title for doc in docs] == ["1.md", "2.md"]
    assert [doc.content for doc in docs] == ["one", "two"]


def test_build_prompt_includes_all_documents() -> None:
    docs = [
        ContextDocument(path="/tmp/1.md", title="plan.md", content="计划"),
        ContextDocument(path="/tmp/2.md", title="risk.md", content="风险"),
    ]

    prompt = build_prompt("请分析证券评估风险。", docs, "仅供研究。")

    assert "请分析证券评估风险。" in prompt
    assert "### 材料 1: plan.md" in prompt
    assert "### 材料 2: risk.md" in prompt
    assert "仅供研究。" in prompt


def test_extract_text_from_response_prefers_direct_text() -> None:
    response = SimpleNamespace(text="直接文本")
    assert extract_text_from_response(response) == "直接文本"


def test_extract_text_from_response_from_candidates() -> None:
    response = SimpleNamespace(
        text="",
        candidates=[
            SimpleNamespace(
                content=SimpleNamespace(
                    parts=[SimpleNamespace(text="第一段"), SimpleNamespace(text="第二段")]
                )
            )
        ],
    )

    assert extract_text_from_response(response) == "第一段\n\n第二段"


def test_extract_text_from_response_from_interaction_outputs() -> None:
    response = SimpleNamespace(
        outputs=[
            SimpleNamespace(text="第一份输出"),
            SimpleNamespace(
                content=SimpleNamespace(parts=[SimpleNamespace(text="第二份输出")])
            ),
        ]
    )

    assert extract_text_from_response(response) == "第一份输出\n\n第二份输出"


def test_parse_response_contains_metrics_and_usage() -> None:
    response = SimpleNamespace(
        text="## 结论\n内容",
        usage_metadata=SimpleNamespace(
            prompt_token_count=12,
            candidates_token_count=34,
            total_token_count=46,
            thoughts_token_count=7,
        ),
    )

    result = parse_response(response, {"attempts": 1}, build_config())

    assert result["analysis_markdown"] == "## 结论\n内容"
    assert result["usage"]["total_token_count"] == 46
    assert result["metrics"]["attempts"] == 1
    assert "<h2>结论</h2>" in result["analysis_html"]


def test_parse_response_raises_when_no_text() -> None:
    response = SimpleNamespace(text="", candidates=[])
    with pytest.raises(ApiCallError):
        parse_response(response, {}, build_config())


def test_is_retryable_error_matches_rate_limit_and_network() -> None:
    assert is_retryable_error(RuntimeError("429 rate limit exceeded"))
    assert is_retryable_error(ConnectionError("network failed"))
    assert not is_retryable_error(ValueError("bad input"))


def test_run_with_retry_succeeds_after_retry(monkeypatch: pytest.MonkeyPatch) -> None:
    state = {"count": 0}

    def request() -> str:
        state["count"] += 1
        if state["count"] < 2:
            raise RuntimeError("429 resourceExhausted")
        return "ok"

    monkeypatch.setattr("gemini_securities_research.time.sleep", lambda *_args: None)
    monkeypatch.setattr("gemini_securities_research.random.uniform", lambda *_args: 0.0)

    result, metrics = run_with_retry(request, max_retries=2, base_delay=0.1, max_jitter=0.0)

    assert result == "ok"
    assert metrics["attempts"] == 2
    assert metrics["retry_count"] == 1


def test_run_with_retry_raises_after_exhaustion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("gemini_securities_research.time.sleep", lambda *_args: None)
    monkeypatch.setattr("gemini_securities_research.random.uniform", lambda *_args: 0.0)

    with pytest.raises(ApiCallError):
        run_with_retry(
            lambda: (_ for _ in ()).throw(RuntimeError("503 service unavailable")),
            max_retries=1,
            base_delay=0.1,
            max_jitter=0.0,
        )


def test_save_outputs_writes_markdown_and_json(tmp_path: Path) -> None:
    result = {
        "model_name": "model-x",
        "generated_at_utc": "2026-04-20T00:00:00+00:00",
        "compliance_notice": "仅供研究",
        "analysis_markdown": "# 标题\n内容",
        "analysis_html": "<h1>标题</h1>",
        "metrics": {"attempts": 1},
        "usage": {"total_token_count": 123},
    }

    paths = save_outputs(result, tmp_path, "report")

    md_path = Path(paths["markdown"])
    json_path = Path(paths["json"])
    assert md_path.exists()
    assert json_path.exists()
    assert "Gemini Deep Research 分析结果" in md_path.read_text(encoding="utf-8")

    loaded = json.loads(json_path.read_text(encoding="utf-8"))
    assert loaded["usage"]["total_token_count"] == 123
