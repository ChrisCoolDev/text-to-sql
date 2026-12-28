"""Business glossary loader reading directly from the repository GLOSSARY.md."""

from __future__ import annotations

from pathlib import Path

DEFAULT_GLOSSARY_PATH = Path(__file__).resolve().parents[2] / "GLOSSARY.md"
_DOMAIN_SECTION_HEADER = "## Domaine crowd-investing"


def load_business_glossary(path: Path | None = None) -> str:
    """Return the crowd-investing business rules section from GLOSSARY.md."""
    target = path if path is not None else DEFAULT_GLOSSARY_PATH
    try:
        raw_text = target.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"Unable to read glossary file {target}: {exc}") from exc

    lines = raw_text.splitlines()
    start_idx: int | None = None
    for idx, line in enumerate(lines):
        if line.strip() == _DOMAIN_SECTION_HEADER:
            start_idx = idx
            break

    if start_idx is None:
        raise ValueError(
            f"Glossary file {target} is missing section {_DOMAIN_SECTION_HEADER!r}."
        )

    section_lines: list[str] = []
    for line in lines[start_idx:]:
        if section_lines and line.startswith("## "):
            break
        section_lines.append(line)

    body = "\n".join(section_lines[1:]).strip()
    if not body:
        raise ValueError(f"Glossary section {_DOMAIN_SECTION_HEADER!r} in {target} is empty.")
    return "\n".join(section_lines).strip()
