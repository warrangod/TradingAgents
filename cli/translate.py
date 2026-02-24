"""Thai language translation of analysis reports via a local Ollama model."""

import json
import os
import urllib.request
import urllib.error
import datetime
from typing import Callable, Optional

TRANSLATION_SYSTEM_PROMPT = (
    "You are a professional financial translator specializing in Thai language.\n"
    "Translate the following financial analysis report from English to Thai.\n"
    "Strictly following the rules below and return only the translated text.\n"
    "\n"
    "Rules:\n"
    "- Translate all narrative text to natural, professional Thai.\n"
    "- Keep all ticker symbols, numbers, percentages, and dates in their original form.\n"
    "- Keep all Markdown formatting (##, ###, **, -, tables, etc.) intact.\n"
    "- Do not add commentary or explanation — only translate the content.\n"
    "- Technical financial terms without a standard Thai equivalent (e.g., \"bullish\","
    ' "bearish", "P/E ratio") may be kept in English.'
)

_SOFT_WORD_LIMIT = 600  # merge small blocks up to this
_HARD_WORD_LIMIT = 1200  # force-split blocks exceeding this


def _ollama_translate(
    text: str,
    model_name: str,
    base_url: str,
    timeout: int,
) -> str:
    """Send a single translation request to Ollama and return the response text."""
    payload = json.dumps({
        "model": model_name,
        "messages": [
            {"role": "system", "content": TRANSLATION_SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        "stream": False,
    }).encode()

    req = urllib.request.Request(
        f"{base_url}/v1/chat/completions",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read())

    content = data["choices"][0]["message"]["content"]
    if not content or not content.strip():
        raise ValueError(
            f"Ollama returned empty content for model '{model_name}'. "
            f"finish_reason={data['choices'][0].get('finish_reason')!r}"
        )
    return content


def _split_at_headings(content: str) -> list[str]:
    """Split Markdown at heading lines, respecting fenced code blocks.

    Every heading line (``^#{1,6} ``) starts a new block **unless** it
    appears inside a fenced code block (triple-backtick).
    """
    lines = content.splitlines(keepends=True)
    blocks: list[str] = []
    current: list[str] = []
    in_fence = False

    for line in lines:
        stripped = line.lstrip()
        # Toggle fenced code block state
        if stripped.startswith("```"):
            in_fence = not in_fence
            current.append(line)
            continue

        # Start a new block at headings (only outside code fences)
        if not in_fence and stripped and stripped[0] == "#":
            # Check it is a real ATX heading: 1-6 '#' followed by a space
            hashes = 0
            for ch in stripped:
                if ch == "#":
                    hashes += 1
                else:
                    break
            if 1 <= hashes <= 6 and len(stripped) > hashes and stripped[hashes] == " ":
                if current:
                    blocks.append("".join(current))
                    current = []

        current.append(line)

    if current:
        blocks.append("".join(current))

    return blocks


def _word_count(text: str) -> int:
    return len(text.split())


def _merge_small_blocks(blocks: list[str], soft_limit: int) -> list[str]:
    """Merge consecutive small blocks until the combined word count exceeds *soft_limit*."""
    if not blocks:
        return blocks

    merged: list[str] = []
    current = blocks[0]

    for block in blocks[1:]:
        if _word_count(current) + _word_count(block) <= soft_limit:
            current += block
        else:
            merged.append(current)
            current = block

    merged.append(current)
    return merged


def _split_oversized(chunks: list[str], hard_limit: int) -> list[str]:
    """Split any chunk exceeding *hard_limit* words at paragraph boundaries (``\\n\\n``)."""
    result: list[str] = []

    for chunk in chunks:
        if _word_count(chunk) <= hard_limit:
            result.append(chunk)
            continue

        # Split at paragraph boundaries
        paragraphs = chunk.split("\n\n")
        current = paragraphs[0]

        for para in paragraphs[1:]:
            if _word_count(current) + _word_count(para) <= hard_limit:
                current += "\n\n" + para
            else:
                if current.strip():
                    result.append(current)
                current = para

        if current.strip():
            result.append(current)

    return result


def _split_markdown_chunks(content: str) -> list[str]:
    """Split Markdown into translation-friendly chunks respecting document structure."""
    blocks = _split_at_headings(content)
    chunks = _merge_small_blocks(blocks, _SOFT_WORD_LIMIT)
    chunks = _split_oversized(chunks, _HARD_WORD_LIMIT)
    return chunks


def translate_report_to_thai(
    report_content: str,
    model_name: str,
    ticker: str,
    ollama_base_url: str = None,
    timeout: int = 180,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> str:
    """Translate a Markdown report to Thai using a local Ollama model.

    Args:
        report_content: Full Markdown text of the English report.
        model_name: Name of the installed Ollama model to use.
        ticker: Ticker symbol, used in the Thai header.
        ollama_base_url: Base URL of the Ollama server.
        timeout: Request timeout in seconds per API call.
        progress_callback: Optional callable invoked after each chunk with
            ``(current_chunk, total_chunks)`` so the caller can display progress.

    Returns:
        Translated Markdown string in Thai, with a localised header.

    Raises:
        urllib.error.URLError: If the Ollama server cannot be reached.
        TimeoutError: If the request exceeds *timeout* seconds.
        KeyError: If the Ollama response has an unexpected shape.
    """
    if ollama_base_url is None:
        ollama_base_url = os.environ.get("OLLAMA_HOST", "http://localhost:11434")
    chunks = _split_markdown_chunks(report_content)
    total = len(chunks)

    if total == 1:
        if progress_callback:
            progress_callback(1, 1)
        translated_body = _ollama_translate(
            chunks[0], model_name, ollama_base_url, timeout
        )
    else:
        translated_sections: list[str] = []
        for idx, chunk in enumerate(chunks, 1):
            translated_sections.append(
                _ollama_translate(chunk, model_name, ollama_base_url, timeout)
            )
            if progress_callback:
                progress_callback(idx, total)
        translated_body = "\n\n".join(translated_sections)

    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = (
        f"# รายงานการวิเคราะห์การซื้อขาย: {ticker}\n\n"
        f"สร้างเมื่อ: {generated_at}  \n"
        f"แปลโดย: {model_name}\n\n"
        "---\n\n"
    )

    return header + translated_body
