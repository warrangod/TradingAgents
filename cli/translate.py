"""Thai language translation of analysis reports via a local Ollama model."""

import json
import urllib.request
import urllib.error
import datetime
from typing import Optional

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

# Approximate word threshold above which the report is split by section.
_SPLIT_WORD_THRESHOLD = 6000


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


def _split_by_sections(content: str) -> list[str]:
    """Split a Markdown report at top-level '## ' headings."""
    lines = content.splitlines(keepends=True)
    sections: list[str] = []
    current: list[str] = []

    for line in lines:
        if line.startswith("## ") and current:
            sections.append("".join(current))
            current = [line]
        else:
            current.append(line)

    if current:
        sections.append("".join(current))

    return sections


def translate_report_to_thai(
    report_content: str,
    model_name: str,
    ticker: str,
    ollama_base_url: str = "http://localhost:11434",
    timeout: int = 180,
) -> str:
    """Translate a Markdown report to Thai using a local Ollama model.

    Args:
        report_content: Full Markdown text of the English report.
        model_name: Name of the installed Ollama model to use.
        ticker: Ticker symbol, used in the Thai header.
        ollama_base_url: Base URL of the Ollama server.
        timeout: Request timeout in seconds per API call.

    Returns:
        Translated Markdown string in Thai, with a localised header.

    Raises:
        urllib.error.URLError: If the Ollama server cannot be reached.
        TimeoutError: If the request exceeds *timeout* seconds.
        KeyError: If the Ollama response has an unexpected shape.
    """
    word_count = len(report_content.split())

    if word_count > _SPLIT_WORD_THRESHOLD:
        sections = _split_by_sections(report_content)
        translated_sections = [
            _ollama_translate(section, model_name, ollama_base_url, timeout)
            for section in sections
        ]
        translated_body = "\n\n".join(translated_sections)
    else:
        translated_body = _ollama_translate(
            report_content, model_name, ollama_base_url, timeout
        )

    generated_at = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    header = (
        f"# รายงานการวิเคราะห์การซื้อขาย: {ticker}\n\n"
        f"สร้างเมื่อ: {generated_at}  \n"
        f"แปลโดย: {model_name}\n\n"
        "---\n\n"
    )

    return header + translated_body
