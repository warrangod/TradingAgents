# Feature Requirements: Thai Language Report Translation

**Branch:** `feature/thai-report-translation`
**Status:** Draft
**Date:** 2026-02-20

---

## 1. Overview

Add an optional post-analysis step that generates a Thai-language version of the final report as a Markdown file. The original English report is preserved unchanged; a second translated file is written alongside it.

Key constraints:
- Translation model: **Ollama only** (local, no API cost)
- Model selection: same interactive pattern used in the existing "Thinking Agents" step
- User must explicitly opt in (default: Y prompt)

---

## 2. User Flow (CLI)

The new prompt is inserted **after** the existing "Display full report" prompt:

```
Analysis Complete!

Save report? [Y]: Y
  ✓ Report saved to: /path/to/reports/AAPL_20260220_143000
    Complete report: complete_report.md

Display full report on screen? [Y]: N

Generate Thai translation report? [Y]:          ← NEW
```

**If user selects Y:**

```
┌─────────────────────────────────────────┐
│ Step: Translation Model                 │
│ Select an Ollama model for translation  │
└─────────────────────────────────────────┘

Select Your [Translation LLM Model]:
  > llama3.2:latest
    qwen2.5:7b
    typhoon2:8b
    ...
(Use arrow keys to navigate, Enter to select)

 Translating report to Thai...

✓ Thai report saved: complete_report_th.md
```

**If user selects N:** skip entirely, no model selection prompt shown.

---

## 3. Translation Scope

Translate only **`complete_report.md`** (the consolidated full report).
Individual section files (`market.md`, `sentiment.md`, etc.) are **not** translated.

---

## 4. Output File

| File | Description |
|------|-------------|
| `complete_report.md` | Original English report — **unchanged** |
| `complete_report_th.md` | New Thai-translated report |

**Header of `complete_report_th.md`:**

```markdown
# รายงานการวิเคราะห์การซื้อขาย: AAPL

Generated: 2026-02-20 14:30:00
Translated to Thai by: <model_name>

---

[translated content...]
```

---

## 5. Translation System Prompt

```
You are a professional financial translator specializing in Thai language.
Translate the following financial analysis report from English to Thai.
Strictly following the rules below and return only the translated text.

Rules:
- Translate all narrative text to natural, professional Thai.
- Keep all ticker symbols, numbers, percentages, and dates in their original form.
- Keep all Markdown formatting (##, ###, **, -, tables, etc.) intact.
- Do not add commentary or explanation — only translate the content.
- Technical financial terms without a standard Thai equivalent (e.g., "bullish",
  "bearish", "P/E ratio") may be kept in English.

Report to translate:
```

---

## 6. Model Selection UI

Only **Ollama** is supported for translation.

**Selection behavior:**
1. Call `_get_ollama_models()` (already exists in `cli/utils.py`) to fetch installed models.
2. Display a `questionary.select()` list — same pattern as `select_shallow_thinking_agent()` when `provider == "ollama"`.
3. If Ollama is unreachable or has no models, print an error and skip the translation step gracefully.

**New function to add in `cli/utils.py`:**

```python
def select_translation_model() -> Optional[str]:
    """Select an Ollama model for Thai translation.

    Returns the model name string, or None if selection fails / user cancels.
    """
```

---

## 7. Translation Logic

**New file: `cli/translate.py`**

```python
def translate_report_to_thai(
    report_content: str,
    model_name: str,
    ollama_base_url: str = "http://localhost:11434",
) -> str:
    """Translate a Markdown report to Thai using a local Ollama model.

    Args:
        report_content: Full Markdown text of the English report.
        model_name: Name of the installed Ollama model to use.
        ollama_base_url: Base URL of the Ollama server.

    Returns:
        Translated Markdown string in Thai.
    """
```

**Implementation notes:**
- Use Ollama's OpenAI-compatible endpoint: `POST /v1/chat/completions`
- Use `urllib.request` (already available in the project — no new deps)
- `stream=False` for simplicity
- Set timeout to **180 seconds** (local models can be slow on large reports)
- If the report exceeds ~6,000 words, split at `## ` section boundaries, translate each section individually, then rejoin

---

## 8. Integration Point in `cli/main.py`

Add the Thai translation prompt immediately after the existing display-report block (around line 1165):

```python
# [EXISTING] Prompt to save report
# [EXISTING] Prompt to display full report on screen

# [NEW] Prompt to generate Thai translation
_handle_thai_translation(final_state, selections, save_path)
```

`_handle_thai_translation()` (private helper in `main.py`) will:
1. Ask user Y/N
2. If Y: call `select_translation_model()` from `cli/utils.py`
3. Show a Rich `console.status()` spinner while translating
4. Call `translate_report_to_thai()` from `cli/translate.py`
5. Write `complete_report_th.md` in the same directory as `complete_report.md`
6. Print confirmation path on success

---

## 9. Error Handling

| Scenario | Behavior |
|----------|----------|
| Ollama server not running | Print `[red]Error: Cannot reach Ollama at localhost:11434. Skipping translation.[/red]` |
| No models installed | Print `[red]No Ollama models found. Skipping translation.[/red]` |
| Translation request timeout | Print `[yellow]Translation timed out. Skipping.[/yellow]` |
| Report was not saved to disk | Translate from in-memory `final_state`; save to `./reports/<ticker>_th.md` as fallback |
| User cancels model selection | Skip translation silently |

All errors exit the translation step gracefully — the main CLI must not crash.

---

## 10. Files to Create / Modify

| Action | File | Change |
|--------|------|--------|
| **Create** | `cli/translate.py` | Translation logic, Ollama API call, section splitting |
| **Modify** | `cli/utils.py` | Add `select_translation_model()` |
| **Modify** | `cli/main.py` | Add `_handle_thai_translation()` and post-analysis prompt |

No new dependencies are required (`urllib.request` and `json` are stdlib).

---

## 11. Out of Scope

- Translation into languages other than Thai (architecture should allow future extension)
- Translation via non-Ollama providers (OpenAI, Anthropic, etc.)
- Displaying the Thai report on-screen after generation
- Translating individual analyst section files

---

## 12. Acceptance Criteria

- [ ] A Y/N prompt for Thai translation appears after analysis, after the display-report prompt
- [ ] Selecting N skips all translation steps with no side effects
- [ ] Ollama model list is fetched dynamically (same as existing analysis model selection)
- [ ] `complete_report.md` (English original) is not modified
- [ ] `complete_report_th.md` is created in the same directory as `complete_report.md`
- [ ] Markdown structure (headings, bullets, tables) is preserved in the Thai file
- [ ] A spinner is shown during translation
- [ ] If Ollama is unavailable, an informative message is shown and the CLI continues normally
- [ ] No new third-party dependencies are introduced
