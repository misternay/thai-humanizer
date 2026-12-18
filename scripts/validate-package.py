#!/usr/bin/env python3
"""Validate thai-humanizer package integrity using Python 3 stdlib only."""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent
EXPECTED_SKILL_NAME = "thai-humanizer"
EXPECTED_LICENSE = "MIT"
MAX_DESCRIPTION_LEN = 1024
HONEYPOT_TERMS = ("penguin",)
IGNORED_MIRROR_NAMES = {".DS_Store"}
PACKAGE_VERSION_PATTERNS = (
    # e.g. "├── SKILL.md   # กติกาหลัก (v2.0.0)" or "`SKILL.md` (v2.0.0)"
    re.compile(r"(?m)\bSKILL\.md`?[^\n]{0,60}?\(?v([0-9]+\.[0-9]+\.[0-9]+)\b"),
    # e.g. "thai-humanizer v2.0.0" or "`thai-humanizer` (v2.0.0)", excluding upstream citelogics-th/thai-humanizer
    re.compile(r"(?m)(?<!citelogics-th/)\bthai-humanizer`?\s*\(?v([0-9]+\.[0-9]+\.[0-9]+)\b"),
    # e.g. Markdown headings naming a package version, excluding upstream repo citations on the same line
    re.compile(
        r"(?m)^#{1,6}[ \t]+(?![^\n]*(?:blader/humanizer|citelogics-th/thai-humanizer))[^\n]*?\bv([0-9]+\.[0-9]+\.[0-9]+)\b"
    ),
)


def read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8").replace("\r\n", "\n").replace("\r", "\n")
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
    # Remove fenced code blocks (``` or ~~~) and inline code (`...`) before scanning links/headings.
    without_fences = re.sub(r"(?ms)^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", "", markdown)
    return re.sub(r"`[^`\n]+`", "", without_fences)


def github_heading_slug(raw_heading: str) -> str:
    # Strip inline Markdown syntax while preserving link text and code text.
    text = re.sub(r"!\[([^\]]*)\]\([^)]+\)", r"\1", raw_heading)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.replace("`", "").replace("*", "").replace("~", "")
    text = text.strip().lower()

    out: list[str] = []
    for ch in text:
        if ch == " ":
            out.append("-")
        elif ch in ("-", "_"):
            out.append(ch)
        else:
            cat = unicodedata.category(ch)
            if cat[0] in ("L", "M", "N"):
                out.append(ch)
    return "".join(out)


def extract_heading_anchors(markdown: str) -> set[str]:
    cleaned = re.sub(r"(?ms)^(`{3,}|~{3,})[^\n]*\n.*?^\1[ \t]*$", "", markdown)
    anchors: set[str] = set()
    counts: dict[str, int] = {}
    for match in re.finditer(r"(?m)^#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$", cleaned):
        base = github_heading_slug(match.group(1))
        if not base:
            continue
        seen = counts.get(base, 0)
        counts[base] = seen + 1
        anchors.add(base if seen == 0 else f"{base}-{seen}")
    return anchors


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
    inline_desc = re.search(
        r'(?m)^description:\s*(?![|>]-?\s*$)["\']?(.+?)["\']?\s*$', yaml_block
    )
    if block_desc:
        description = " ".join(block_desc.group(1).split())
    elif inline_desc:
        description = inline_desc.group(1).strip()
    else:
        raise SystemExit("SKILL.md frontmatter must define a non-empty 'description'")

    if not description:
        raise SystemExit("SKILL.md frontmatter 'description' must not be empty")
    if len(description) > MAX_DESCRIPTION_LEN:
        raise SystemExit(
            f"SKILL.md frontmatter 'description' exceeds {MAX_DESCRIPTION_LEN} chars "
            f"(got {len(description)})"
        )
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
        re.search(
            r'(?m)^[ \t]+version:\s*["\']?([0-9]+\.[0-9]+\.[0-9]+)["\']?\s*$',
            metadata_block,
        ),
        "SKILL.md frontmatter must define metadata.version as semver (X.Y.Z)",
    ).group(1)

    return skill_version


def validate_versions(changelog_text: str, readme_text: str, tests_text: str, skill_version: str) -> None:
    changelog_version = require_match(
        re.search(r"(?m)^## ([0-9]+\.[0-9]+\.[0-9]+)(?:\s|$)", changelog_text),
        "CHANGELOG.md must start with a '## X.Y.Z' version heading",
    ).group(1)
    if changelog_version != skill_version:
        raise SystemExit(
            f"Version mismatch: SKILL.md has {skill_version}, CHANGELOG.md latest is {changelog_version}"
        )

    for label, text in (("README.md", readme_text), ("tests/edits-th.md", tests_text)):
        found: list[str] = []
        for pattern in PACKAGE_VERSION_PATTERNS:
            found.extend(pattern.findall(text))
        if not found:
            raise SystemExit(f"Expected package version tag 'v{skill_version}' in {label}")
        mismatched = sorted({ver for ver in found if ver != skill_version})
        if mismatched:
            raise SystemExit(
                f"Version mismatch in {label}: found {mismatched}, expected {skill_version}"
            )


def validate_patterns(skill_text: str, readme_text: str, markdown_files: list[Path]) -> int:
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

    # Check §N cross-references across SKILL.md, README.md, CHANGELOG.md, references/, and tests/.
    for md_file in markdown_files:
        refs = sorted({int(n) for n in re.findall(r"§([0-9]+)", read_text(md_file))})
        invalid_refs = [n for n in refs if not 1 <= n <= pattern_count]
        if invalid_refs:
            raise SystemExit(
                f"Invalid pattern references in {md_file.relative_to(ROOT)}: {invalid_refs} "
                f"(expected 1..{pattern_count})"
            )

    return pattern_count


def validate_multi_agent_mirror() -> None:
    root_skill = ROOT / "SKILL.md"
    if not root_skill.is_file() or root_skill.is_symlink():
        raise SystemExit("Root SKILL.md must be a regular file, not a symlink")

    skills_dir = ROOT / "skills"
    mirrored_dir = skills_dir / EXPECTED_SKILL_NAME
    mirrored_skill = mirrored_dir / "SKILL.md"
    expected_skills = {root_skill}

    if (ROOT / ".git").exists() or skills_dir.exists():
        expected_skills.add(mirrored_skill)
        if not mirrored_dir.is_dir() or mirrored_dir.is_symlink():
            raise SystemExit(
                f"{mirrored_dir.relative_to(ROOT)} must exist as a regular directory"
            )

        # Ensure no unexpected sibling files/directories inside skills/.
        skills_children = sorted(
            p.name for p in skills_dir.iterdir() if p.name not in IGNORED_MIRROR_NAMES
        )
        if skills_children != [EXPECTED_SKILL_NAME]:
            raise SystemExit(
                f"Unexpected entries in skills/: {skills_children} "
                f"(expected only ['{EXPECTED_SKILL_NAME}'])"
            )

        # Build exact expected relative file map: {rel_in_mirror: source_path}.
        expected_files: dict[Path, Path] = {Path("SKILL.md"): root_skill}
        root_refs = ROOT / "references"
        if root_refs.is_dir():
            for src in sorted(root_refs.rglob("*")):
                if src.name in IGNORED_MIRROR_NAMES:
                    continue
                if src.is_symlink():
                    raise SystemExit(f"Symlinks are not allowed in references/: {src.relative_to(ROOT)}")
                if src.is_file():
                    expected_files[Path("references") / src.relative_to(root_refs)] = src

        actual_entries = sorted(mirrored_dir.rglob("*"))
        actual_files: set[Path] = set()
        expected_dirs: set[Path] = set()
        for rel_file in expected_files:
            for parent in rel_file.parents:
                if parent != Path("."):
                    expected_dirs.add(parent)

        for entry in actual_entries:
            if entry.name in IGNORED_MIRROR_NAMES:
                continue
            rel = entry.relative_to(mirrored_dir)
            if entry.is_symlink():
                raise SystemExit(
                    f"Symlink not allowed in mirrored package: {entry.relative_to(ROOT)}"
                )
            if entry.is_dir():
                if rel not in expected_dirs:
                    raise SystemExit(
                        f"Unexpected directory in mirrored package: {entry.relative_to(ROOT)}"
                    )
            elif entry.is_file():
                actual_files.add(rel)

        expected_file_set = set(expected_files)
        if actual_files != expected_file_set:
            extra = sorted(str(p) for p in actual_files - expected_file_set)
            missing = sorted(str(p) for p in expected_file_set - actual_files)
            raise SystemExit(
                f"Mirrored package file mismatch in {mirrored_dir.relative_to(ROOT)} "
                f"(extra={extra}, missing={missing})"
            )

        for rel_file, src in sorted(expected_files.items()):
            dst = mirrored_dir / rel_file
            if dst.read_bytes() != src.read_bytes():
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


def validate_markdown_links(markdown_files: list[Path]) -> None:
    link_pattern = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
    anchors_cache: dict[Path, set[str]] = {
        md_file.resolve(): extract_heading_anchors(read_text(md_file))
        for md_file in markdown_files
    }
    broken: list[str] = []

    for md_file in markdown_files:
        cleaned = strip_code_spans_and_blocks(read_text(md_file))
        for raw_target in link_pattern.findall(cleaned):
            target = raw_target.strip("<>")
            if not target or re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target):
                continue

            if "#" in target:
                path_raw, fragment_raw = target.split("#", 1)
            else:
                path_raw, fragment_raw = target, ""

            path_part = unquote(path_raw.split("?", 1)[0])
            fragment = unquote(fragment_raw).strip().lower()

            if path_part:
                resolved = (md_file.parent / path_part).resolve()
                if not resolved.is_relative_to(ROOT):
                    broken.append(
                        f"{md_file.relative_to(ROOT)} -> {target} (escapes repository root)"
                    )
                    continue
                if not resolved.exists():
                    broken.append(f"{md_file.relative_to(ROOT)} -> {target} (missing target)")
                    continue
                target_md = resolved
            else:
                target_md = md_file.resolve()

            if fragment:
                if target_md.suffix.lower() == ".md":
                    target_anchors = anchors_cache.get(target_md)
                    if target_anchors is None:
                        target_anchors = extract_heading_anchors(read_text(target_md))
                        anchors_cache[target_md] = target_anchors
                    if fragment not in target_anchors:
                        broken.append(
                            f"{md_file.relative_to(ROOT)} -> {target} "
                            f"(missing anchor '#{fragment}')"
                        )

    if broken:
        raise SystemExit("Broken Markdown links:\n  - " + "\n  - ".join(broken))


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
    tests_text = read_text(ROOT / "tests" / "edits-th.md")

    markdown_files = sorted(
        p for p in ROOT.rglob("*.md") if ".git" not in p.parts and p.is_file()
    )

    skill_version = validate_frontmatter(skill_text)
    validate_versions(changelog_text, readme_text, tests_text, skill_version)
    pattern_count = validate_patterns(skill_text, readme_text, markdown_files)
    validate_multi_agent_mirror()
    validate_markdown_links(markdown_files)
    validate_no_honeypots(markdown_files)

    print(
        f"thai-humanizer v{skill_version} package is valid "
        f"({pattern_count} patterns, {len(markdown_files)} markdown files checked)."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
