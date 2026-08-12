#!/usr/bin/env python3
"""Download public Stepik course content for fast offline reference."""

from __future__ import annotations

import argparse
import json
import re
import time
from html import unescape
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import Request, urlopen


API = "https://stepik.org/api"


def fetch(resource: str, ids: list[int]) -> list[dict]:
    result: list[dict] = []
    for start in range(0, len(ids), 50):
        batch = ids[start : start + 50]
        query = urlencode([("ids[]", item_id) for item_id in batch])
        request = Request(f"{API}/{resource}?{query}", headers={"User-Agent": "stepik-offline-cache/1.0"})
        for attempt in range(5):
            try:
                with urlopen(request, timeout=30) as response:
                    result.extend(json.load(response)[resource])
                break
            except Exception:
                if attempt == 4:
                    raise
                time.sleep(2**attempt)
    return result


def safe_name(value: str) -> str:
    value = re.sub(r"[\\/:*?\"<>|]", "_", value).strip(" .")
    return value[:100] or "untitled"


def html_to_text(value: str) -> str:
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.I)
    value = re.sub(r"</(?:p|div|li|h[1-6]|pre)>", "\n", value, flags=re.I)
    value = re.sub(r"<[^>]+>", "", value)
    value = unescape(value).replace("\xa0", " ")
    return re.sub(r"\n{3,}", "\n\n", value).strip()


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("course_id", type=int)
    parser.add_argument("--output", type=Path, default=Path(".offline-stepik"))
    args = parser.parse_args()

    course = fetch("courses", [args.course_id])[0]
    sections = fetch("sections", course["sections"])
    units = fetch("units", [unit for section in sections for unit in section["units"]])
    lessons = fetch("lessons", sorted({unit["lesson"] for unit in units}))
    steps = fetch("steps", [step for lesson in lessons for step in lesson["steps"]])

    section_by_id = {section["id"]: section for section in sections}
    lesson_by_id = {lesson["id"]: lesson for lesson in lessons}
    steps_by_lesson: dict[int, list[dict]] = {}
    for step in steps:
        steps_by_lesson.setdefault(step["lesson"], []).append(step)

    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    index = [f"# {course['title']}", "", f"Course ID: {args.course_id}", ""]
    manifest = {"course": course, "sections": sections, "units": units, "lessons": lessons, "steps": steps}
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    for unit in sorted(units, key=lambda item: (item["section"], item["position"])):
        section = section_by_id[unit["section"]]
        lesson = lesson_by_id[unit["lesson"]]
        section_dir = root / f"{section['position']:02d}-{safe_name(section['title'])}"
        lesson_file = section_dir / f"{unit['position']:02d}-{safe_name(lesson['title'])}.md"
        section_dir.mkdir(parents=True, exist_ok=True)
        lines = [f"# {lesson['title']}", "", f"[Открыть на Stepik]({lesson['canonical_url']})", ""]
        for step in sorted(steps_by_lesson.get(lesson["id"], []), key=lambda item: item["position"]):
            block = step.get("block") or {}
            lines.extend([f"## Шаг {step['position']} · {block.get('name', 'unknown')}", ""])
            text = html_to_text(block.get("text") or "")
            lines.extend([text or "_(Текст недоступен через публичный API.)_", ""])
        lesson_file.write_text("\n".join(lines), encoding="utf-8")
        index.append(f"- [{section['title']} — {lesson['title']}]({lesson_file.relative_to(root).as_posix()})")

    (root / "README.md").write_text("\n".join(index) + "\n", encoding="utf-8")
    print(f"Cached {len(sections)} sections, {len(lessons)} lessons and {len(steps)} steps in {root}")


if __name__ == "__main__":
    main()
