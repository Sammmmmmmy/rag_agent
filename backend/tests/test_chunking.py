from __future__ import annotations

from app.services.chunking import build_embedding_text, chunk_markdown


def test_heading_paths_and_source_slices():
    source = (
        "# 标题\n"
        "这是引言。\n\n"
        "## 退款\n"
        "退款需要在 7 天内申请。\n\n"
        "### 入口\n"
        "在我的订单页申请退款。\n"
    )
    chunks = chunk_markdown(source, target_chars=20, max_chars=80, overlap_chars=5)
    assert [chunk.heading_path for chunk in chunks] == [
        ["标题"],
        ["标题", "退款"],
        ["标题", "退款", "入口"],
    ]
    assert all(source[chunk.char_start:chunk.char_end] == chunk.content for chunk in chunks)
    assert "这是引言" in chunks[0].content
    assert "退款需要在 7 天内申请" in chunks[1].content
    assert "在我的订单页申请退款" in chunks[2].content
    assert "## 退款" not in "".join(chunk.content for chunk in chunks)


def test_preamble_and_heading_without_body():
    no_body = chunk_markdown(
        "# 标题\n## 子标题\n正文内容。\n",
        target_chars=20,
        max_chars=80,
        overlap_chars=0,
    )
    assert len(no_body) == 1
    assert no_body[0].heading_path == ["标题", "子标题"]
    assert no_body[0].content == "正文内容。"

    preamble = chunk_markdown(
        "前言内容。\n\n# 标题\n正文内容。\n",
        target_chars=20,
        max_chars=80,
        overlap_chars=0,
    )
    assert [chunk.heading_path for chunk in preamble] == [[], ["标题"]]
    assert preamble[0].content == "前言内容。"


def test_long_section_has_overlap_and_exact_slices():
    source = "# 标题\n" + "。".join(f"句子{i}内容" for i in range(30)) + "。"
    chunks = chunk_markdown(source, target_chars=30, max_chars=60, overlap_chars=12)
    assert len(chunks) > 2
    assert all(source[chunk.char_start:chunk.char_end] == chunk.content for chunk in chunks)
    assert any(
        current.char_start < previous.char_end
        for previous, current in zip(chunks, chunks[1:])
    )
    assert all(chunk.heading_path == ["标题"] for chunk in chunks)


def test_table_stays_atomic_when_larger_than_normal_limit():
    table = "| 套餐 | 价格 |\n| --- | --- |\n| 基础 | 10元 |"
    source = "# 套餐\n" + table
    chunks = chunk_markdown(source, target_chars=10, max_chars=20, overlap_chars=0)
    assert len(chunks) == 1
    assert chunks[0].content == table


def test_empty_and_heading_only_documents():
    assert chunk_markdown("   \n", target_chars=20, max_chars=80) == []
    assert chunk_markdown("# 只有标题\n", target_chars=20, max_chars=80) == []


def test_embedding_text_includes_heading_path():
    text = build_embedding_text(["套餐", "退款"], "退款需要申请")
    assert "套餐" in text
    assert "退款需要申请" in text
