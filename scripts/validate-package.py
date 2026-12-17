#!/usr/bin/env python3
"""Validate thai-humanizer package integrity using Python 3 stdlib only."""

from __future__ import annotations

import re
import sys
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_SKILL_NAME = "thai-humanizer"
EXPECTED_LICENSE = "MIT"
HONEYPOT_TERMS = ("penguin", "ainopenguin")


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError as exc:
        raise SystemExit(f"Cannot read {path.relative_to(ROOT)}: {exc}") from exc


def require_match(match: re.Match[str] | None, message: str) -> re.Match[str]:
    if match is None:
        raise SystemExit(message)
    return match


def parse_numbered_patterns(matches: list[tuple[str, str]], where: str) -> dict[int, str]:
    numbers = [int(num) for num, _ in matches]
    repeated = sorted({num for num in numbers if numbers.count(num) > 1})
    if repeated:
        raise SystemExit(f"Duplicate pattern numbers in {where}: {repeated}")
    return {int(num): title.strip() for num, title in matches}


def strip_code_spans_and_blocks(markdown: str) -> str:
    # Remove fenced code blocks (``` or ~~~) and inline code (`...`) before scanning links.
    without_fences = re.sub(r"(?ms)^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", "", markdown)
    return re.sub(r"`[^`\n]+`", "", without_fences)


def validate_frontmatter(skill_text: str) -> str:
    yaml_block = require_match(
        re.match(r"\A---\n(.*?)\n---\n", skill_text, re.DOTALL),
        "SKILL.md must start with YAML frontmatter delimited by ---",
    ).group(1)

    for forbidden_field in ("version:", "compatibility:", "allowed-tools:"):
        if re.search(rf"(?m)^{re.escape(forbidden_field)}", yaml_block):
            raise SystemExit(
                f"Remove unsupported top-level YAML frontmatter field: {forbidden_field[:-1]}"
            )

    name_value = require_match(
        re.search(r'(?m)^name:\s*["\']?([^"\'\n]+?)["\']?\s*$', yaml_block),
        "SKILL.md frontmatter must define 'name'",
    ).group(1)
    if name_value != EXPECTED_SKILL_NAME:
        raise SystemExit(
            f"Expected frontmatter name '{EXPECTED_SKILL_NAME}', got '{name_value}'"
        )

    block_desc = re.search(r"(?m)^description:\s*[|>]-?\n((?:[ \t]+.*\n)+)", yaml_block + "\n")
    inline_desc = re.search(r'(?m)^description:\s*(?![|>]-?\s*$)["\']?(.+?)["\']?\s*$', yaml_block)
    if block_desc:
        description = " ".join(block_desc.group(1).split())
    elif inline_desc:
        description = inline_desc.group(1).strip()
    else:
        raise SystemExit("SKILL.md frontmatter must define a non-empty 'description'")

    if not description:
        raise SystemExit("SKILL.md frontmatter 'description' must not be empty")
    if "wikipedia" in description.lower():
        raise SystemExit(
            "Drop Wikipedia reference from SKILL.md frontmatter description "
            "(keep credit in Sources / README.md)"
        )

    license_value = require_match(
        re.search(r'(?m)^license:\s*["\']?([^"\'\n]+?)["\']?\s*$', yaml_block),
        "SKILL.md frontmatter must define 'license'",
    ).group(1)
    if license_value != EXPECTED_LICENSE:
        raise SystemExit(
            f"Expected frontmatter license '{EXPECTED_LICENSE}', got '{license_value}'"
        )

    metadata_block = require_match(
        re.search(r"(?m)^metadata:\s*\n((?:[ \t]+.+\n)+)", yaml_block + "\n"),
        "SKILL.md frontmatter must define a 'metadata' block",
    ).group(1)
    skill_version = require_match(
        re.search(r'(?m)^[ \t]+version:\s*["\']?([0-9]+\.[0-9]+\.[0-9]+)["\']?\s*$', metadata_block),
        "SKILL.md frontmatter must define metadata.version as semver (X.Y.Z)",
    ).group(1)

    return skill_version


def validate_changelog_version(changelog_text: str, skill_version: str) -> None:
    changelog_version = require_match(
        re.search(r"(?m)^## ([0-9]+\.[0-9]+\.[0-9]+)(?:\s|$)", changelog_text),
        "CHANGELOG.md must start with a '## X.Y.Z' version heading",
    ).group(1)
    if changelog_version != skill_version:
        raise SystemExit(
            f"Version mismatch: SKILL.md has {skill_version}, CHANGELOG.md latest is {changelog_version}"
        )


def validate_patterns(skill_text: str, readme_text: str) -> int:
    skill_patterns = parse_numbered_patterns(
        re.findall(r"(?m)^### ([0-9]+)\. (.+)$", skill_text),
        "SKILL.md",
    )
    pattern_numbers = list(skill_patterns)
    pattern_count = len(pattern_numbers)
    if pattern_count == 0 or pattern_numbers != list(range(1, pattern_count + 1)):
        raise SystemExit(
            f"SKILL.md patterns must be numbered sequentially from 1 without gaps: {pattern_numbers}"
        )

    readme_patterns = parse_numbered_patterns(
        re.findall(r"(?m)^\| ([0-9]+) \| \*\*(.+?)\*\* \|", readme_text),
        "README.md pattern tables",
    )
    if sorted(readme_patterns) != pattern_numbers:
        raise SystemExit(
            f"README.md pattern tables must list 1..{pattern_count} once each: {sorted(readme_patterns)}"
        )

    mismatched = [
        f"#{num}: README has {readme_patterns[num]!r}, SKILL.md has {title!r}"
        for num, title in skill_patterns.items()
        if readme_patterns[num] != title
    ]
    if mismatched:
        raise SystemExit("README.md pattern titles do not match SKILL.md: " + "; ".join(mismatched))

    expected_heading = f"## Pattern ทั้ง {pattern_count} ข้อ"
    if expected_heading not in readme_text:
        raise SystemExit(f"README.md must include the section heading '{expected_heading}'")

    # Check §N cross-references in SKILL.md and supporting docs.
    for rel_path in (
        Path("SKILL.md"),
        Path("references/banned-words-th.md"),
        Path("references/examples-th.md"),
        Path("tests/edits-th.md"),
    ):
        target = ROOT / rel_path
        if target.is_file():
            refs = sorted({int(n) for n in re.findall(r"§([0-9]+)", read_text(target))})
            invalid_refs = [n for n in refs if not 1 <= n <= pattern_count]
            if invalid_refs:
                raise SystemExit(
                    f"Invalid pattern references in {rel_path}: {invalid_refs} "
                    f"(expected 1..{pattern_count})"
                )

    return pattern_count


def validate_multi_agent_mirror() -> None:
    root_skill = ROOT / "SKILL.md"
    if not root_skill.is_file() or root_skill.is_symlink():
        raise SystemExit("Root SKILL.md must be a regular file, not a symlink")

    mirrored_dir = ROOT / "skills" / EXPECTED_SKILL_NAME
    mirrored_skill = mirrored_dir / "SKILL.md"
    expected_skills = {root_skill}

    if (ROOT / ".git").exists() or (ROOT / "skills").exists():
        expected_skills.add(mirrored_skill)
        if not mirrored_skill.is_file() or mirrored_skill.is_symlink():
            raise SystemExit(
                f"{mirrored_skill.relative_to(ROOT)} must exist as a regular file (not a symlink)"
            )
        if mirrored_skill.read_bytes() != root_skill.read_bytes():
            raise SystemExit(
                f"Sync mismatch: {mirrored_skill.relative_to(ROOT)} differs from SKILL.md"
            )

        root_refs = ROOT / "references"
        mirrored_refs = mirrored_dir / "references"
        if root_refs.is_dir():
            expected_ref_names = sorted(p.name for p in root_refs.iterdir() if p.is_file())
            if not mirrored_refs.is_dir():
                raise SystemExit(
                    f"Missing mirrored references directory: {mirrored_refs.relative_to(ROOT)}"
                )
            actual_ref_names = sorted(p.name for p in mirrored_refs.iterdir() if p.is_file())
            if actual_ref_names != expected_ref_names:
                raise SystemExit(
                    f"Mirrored references file list mismatch: expected {expected_ref_names}, "
                    f"got {actual_ref_names}"
                )
            for name in expected_ref_names:
                src = root_refs / name
                dst = mirrored_refs / name
                if dst.is_symlink() or dst.read_bytes() != src.read_bytes():
                    raise SystemExit(
                        f"Sync mismatch: {dst.relative_to(ROOT)} differs from {src.relative_to(ROOT)}"
                    )

    found_skills = {p for p in ROOT.rglob("SKILL.md") if ".git" not in p.parts}
    if found_skills != expected_skills:
        extra = sorted(str(p.relative_to(ROOT)) for p in found_skills - expected_skills)
        missing = sorted(str(p.relative_to(ROOT)) for p in expected_skills - found_skills)
        raise SystemExit(
            f"Unexpected SKILL.md layout (extra={extra}, missing={missing})"
        )


def validate_relative_markdown_links(markdown_files: list[Path]) -> None:
    link_pattern = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    broken: list[str] = []

    for md_file in markdown_files:
        cleaned = strip_code_spans_and_blocks(read_text(md_file))
        for raw_target in link_pattern.findall(cleaned):
            target = raw_target.strip("<>")
            if (
                not target
                or target.startswith("#")
                or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)
            ):
                continue
            path_part = unquote(target.split("#", 1)[0].split("?", 1)[0])
            if not path_part:
                continue
            resolved = (md_file.parent / path_part).resolve()
            if not resolved.exists():
                broken.append(f"{md_file.relative_to(ROOT)} -> {target}")

    if broken:
        raise SystemExit("Broken relative Markdown links:\n  - " + "\n  - ".join(broken))


def validate_no_honeypots(markdown_files: list[Path]) -> None:
    hits: list[str] = []
    for path in markdown_files:
        content_lower = read_text(path).lower()
        for term in HONEYPOT_TERMS:
            if term in content_lower:
                hits.append(f"{path.relative_to(ROOT)} contains forbidden honeypot term '{term}'")
    if hits:
        raise SystemExit("Wikipedia honeypot check failed:\n  - " + "\n  - ".join(hits))


def main() -> int:
    skill_text = read_text(ROOT / "SKILL.md")
    readme_text = read_text(ROOT / "README.md")
    changelog_text = read_text(ROOT / "CHANGELOG.md")

    skill_version = validate_frontmatter(skill_text)
    validate_changelog_version(changelog_text, skill_version)
    pattern_count = validate_patterns(skill_text, readme_text)
    validate_multi_agent_mirror()

    markdown_files = sorted(
        p for p in ROOT.rglob("*.md") if ".git" not in p.parts and p.is_file()
    )
    validate_relative_markdown_links(markdown_files)
    validate_no_honeypots(markdown_files)

    print(
        f"thai-humanizer v{skill_version} package is valid "
        f"({pattern_count} patterns, {len(markdown_files)} markdown files checked)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
