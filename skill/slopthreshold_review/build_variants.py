#!/usr/bin/env python3
"""Assemble the three installable editions of the SlopThreshold Review skill.

One source tree, three distributions - no hand-maintained copies:

  dist/core/          SlopThreshold Review (Core): stack references +
                      generic guide (no SonarQube module, no house
                      library checks). For any .NET/frontend repo.
  dist/sonar/         SlopThreshold Review (Sonar): Core + SonarQube
                      module + generic guide.
  dist/zheaisnsaabn/  SlopThreshold Review (ZhEaIsNsAaBn Libraries):
                      Sonar + house libraries module + the full guide
                      with the ZhEaIsNsAaBn package map.

The generic guide is generated from the full guide: \u00a70 (house package map)
is replaced with generic library rules under the same ST-LIB IDs, and all
house branding is scrubbed. The build fails if a scrubbed variant still
contains house identifiers or references a file it does not ship.
"""
import pathlib
import re
import shutil
import sys

HERE = pathlib.Path(__file__).resolve().parent
DIST = HERE / "dist"

SONAR_MD = "sonar.md"
HOUSE_LIBRARIES_MD = "house-libraries.md"
STYLE_GUIDE_MD = "style-guide.md"
SKILL_MD = "SKILL.md"
# The build source is not an installable skill: named so skill installers
# scanning the repo for SKILL.md never offer the raw source as a variant.
SOURCE_SKILL_MD = "SKILL.source.md"

GENERIC_SECTION_0 = """## 0. Libraries - prefer maintained packages

- **ST-LIB-01 [REQUIRED]** Before writing infrastructure code, check whether a maintained, health-gate-passing package already covers the need. If one does, use it; do not rewrite it in the project.
- **ST-LIB-02 [REQUIRED]** Hand-rolling a duplicate of a maintained package's core feature needs a `BYPASS-LIB` tag naming the reason and the alternative. "We might need it different later" is not a reason.
- **ST-LIB-03 [DEFAULT]** When nothing covers a reusable need, write it in the project behind a small interface and mark it as a library candidate with a tracking issue, so it can be extracted without a rewrite.
- **ST-LIB-04 [REQUIRED]** Exact signatures live in each package's documentation. Never guess an overload; open the docs.
- **ST-LIB-05 [REQUIRED]** Packages come from the project's configured feeds with package source mapping and exact version pins. Credentials never go in a repository feed config.
- **ST-LIB-06 [REQUIRED]** Bypassing one library needs a `BYPASS-LIB` tag for that package ID. A bypass for one package never covers another.

Prefer libraries the project already references over adding a second package for the same job. Wrap third-party packages behind your own interface at architectural boundaries (persistence, messaging, external APIs) so a swap stays a one-file change; inside a boundary, use the package directly.

- **ST-LIB-07 [REQUIRED]** One result model per codebase: do not run two competing result/envelope types side by side.
- **ST-LIB-08 [REQUIRED]** Prefer the framework's built-in OpenAPI support (Microsoft.AspNetCore.OpenApi) over legacy generators; document examples with schema transformers.
- **ST-LIB-09 [REQUIRED]** No Xamarin (MAUI is the successor), no runtime-reflection mapper (mapping is source-generated), no embedded database without a health-gate decision recorded in the project guide.
- **ST-LIB-10 [DEFAULT]** Auth: use ASP.NET Core JWT bearer <redacted>, behind the project's auth boundary, unless the project guide chooses a maintained identity library through the health gate.
- **ST-LIB-11 [DEFAULT]** Real-time hubs: build hub handling in the project behind a small interface; adopt a maintained package only on a real need, through the health gate.
- **ST-LIB-12 [DEFAULT]** API versioning: version contracts explicitly (for example `contracts/v1/`); add a versioning package only on a real need, through the health gate.
"""

SCRUB = [
    ("`--zh-*` custom properties", "CSS custom properties"),
    ("(`--zh-*`)", "(CSS custom properties)"),
    ("--zh-*", "design-token"),
    ("ZhEaIsNsAaBn.PrintPDF", "Contoso.PrintPdf"),
    ("candidate for ZhEaIsNsAaBn.<Area>", "library candidate"),
    ("duplicates an Available library", "duplicates a maintained library"),
    ("Check the library map before judging infrastructure code: a covering Available package must be used", "Check \u00a70 before judging infrastructure code: a covering maintained package must be used"),
    ("ZhEaIsNsAaBn", "the project"),
    ("zheaisnsaabn", "the project"),
]


def generic_guide(full: str) -> str:
    start = full.index("## 0. Libraries \u2014 must use")
    end = full.index("## 1. Naming")
    out = full[:start] + GENERIC_SECTION_0 + "\n" + full[end:]
    for old, new in SCRUB:
        out = out.replace(old, new)
    return out


def _yaml_block_scalar(value: str) -> str:
    """Folded block scalar: safe for values containing ': ' or quotes."""
    lines = value.split("\n")
    return ">-\n" + "\n".join(f"  {line}" for line in lines)


def skill_yaml(name: str, description: str) -> str:
    return f"name: {name}\ndescription: {_yaml_block_scalar(description)}\n"


def _parse_identity_yaml(text: str) -> dict:
    """Parse the name/description subset this builder emits.

    Handles a plain name scalar and a folded block-scalar description.
    Returns the fields found; anything else is ignored.
    """
    fields = {}
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        if line.startswith("name: "):
            fields["name"] = line[len("name: "):].strip()
            index += 1
        elif line.startswith("description: >-"):
            block = []
            index += 1
            while index < len(lines) and lines[index].startswith("  "):
                block.append(lines[index][2:])
                index += 1
            fields["description"] = " ".join(block)
        else:
            index += 1
    return fields


def _check_identity_yaml(label: str, text: str, name: str, description: str, failures: list) -> None:
    """Round-trip the emitted identity YAML.

    A plain (unquoted) scalar containing ': ' is invalid YAML - skill
    installers reject the whole file. The round-trip plus the plain-scalar
    scan keep that failure class out of every emitted variant.
    """
    for line in text.split("\n"):
        if line.startswith("  ") or ": " not in line:
            continue
        key, _, value = line.partition(": ")
        if key in ("name", "description", "license") and ": " in value:
            failures.append(f"{label}: plain YAML scalar for {key} contains ': '")
    parsed = _parse_identity_yaml(text)
    if parsed.get("name") != name:
        failures.append(f"{label}: identity YAML name does not round-trip")
    if parsed.get("description") != " ".join(description.split("\n")):
        failures.append(f"{label}: identity YAML description does not round-trip")


VARIANTS = {
    "core": {
        "name": "slopthreshold_review",
        "description": "SlopThreshold Review (Core): review .NET (incl. .NET MAUI), Python, Angular, React, React Native and Astro code with a tiered style guide (REQUIRED/DEFAULT rules, OVERRIDE/BYPASS tags), a third-party health gate, and judgment-only findings that never re-report what analyzers and formatters already catch.",
        "modules": [],
        "guide": "generic",
    },
    "sonar": {
        "name": "slopthreshold_review_sonar",
        "description": "SlopThreshold Review (Sonar): review .NET (incl. .NET MAUI), Python, Angular, React, React Native and Astro code with a tiered style guide, a third-party health gate, and SonarQube awareness: gate reading, repeat mining into local enforcement, and severity-drift checks - without re-reporting what Sonar already owns.",
        "modules": [SONAR_MD],
        "guide": "generic",
    },
    "zheaisnsaabn": {
        "name": "slopthreshold_review_zheaisnsaabn",
        "description": "SlopThreshold Review (ZhEaIsNsAaBn Libraries): review .NET (incl. .NET MAUI), Python, Angular, React, React Native and Astro code against the ZhEaIsNsAaBn Generalized Style Guide with its library package map, SonarQube repeat mining, and judgment-only findings. For ZhEaIsNsAaBn-adopting repositories.",
        "modules": [SONAR_MD, HOUSE_LIBRARIES_MD],
        "guide": "full",
    },
}

CORE_REFERENCES = ["dotnet.md", "python.md", "infra.md", "angular.md", "react.md", "react-native.md", "astro.md", "seo.md", "ai-readiness.md"]
HOUSE_TOKENS = ["ZhEaIsNsAaBn", "zheaisnsaabn", "--zh-"]


def strip_blocks(md: str, keep: str) -> str:
    """keep='muse' drops standard-only blocks; keep='standard' drops muse-only blocks."""
    drop = "standard-only" if keep == "muse" else "muse-only"
    md = re.sub(rf"<!-- {drop} -->.*?<!-- /{drop} -->\n?", "", md, flags=re.S)
    md = re.sub(r"<!-- /?(?:muse-only|standard-only) -->\n?", "", md)
    return md


STANDARD_NAMES = {
    "core": "slopthreshold-review",
    "sonar": "slopthreshold-review-sonar",
    "zheaisnsaabn": "slopthreshold-review-zheaisnsaabn",
}

STANDARD_DESCRIPTIONS = {
    "core": "SlopThreshold Review (Core): senior-level code review for .NET (including .NET MAUI), Python, Angular, React, React Native and Astro. Use when reviewing code, diffs or pull requests: applies a tiered style guide with REQUIRED/DEFAULT rules and OVERRIDE/BYPASS tags, a third-party package health gate, and judgment-only findings that never re-report what analyzers and formatters already catch.",
    "sonar": "SlopThreshold Review (Sonar): senior-level code review for .NET (including .NET MAUI), Python, Angular, React, React Native and Astro, with SonarQube awareness. Use when reviewing code, diffs or pull requests in a repo that uses SonarQube: tiered style guide with OVERRIDE/BYPASS tags, package health gate, Sonar gate reading, repeat mining into local enforcement, and severity-drift checks.",
    "zheaisnsaabn": "SlopThreshold Review (ZhEaIsNsAaBn Libraries): senior-level code review for .NET (including .NET MAUI), Python, Angular, React, React Native and Astro against the ZhEaIsNsAaBn Generalized Style Guide with its library package map, SonarQube repeat mining, and judgment-only findings. Use when reviewing code in ZhEaIsNsAaBn-adopting repositories.",
}


def build() -> int:
    full_guide = (HERE / "references" / STYLE_GUIDE_MD).read_text(encoding="utf-8")
    generic = generic_guide(full_guide)
    skill_md = (HERE / SOURCE_SKILL_MD).read_text(encoding="utf-8")
    failures = []

    if DIST.exists():
        shutil.rmtree(DIST)
    for variant, cfg in VARIANTS.items():
        guide_text = _guide_for(cfg, full_guide, generic)
        _build_muse_variant(variant, cfg, skill_md, guide_text, failures)
    # Standard-format variants (Agent Skills spec, agentskills.io): same
    # content, YAML frontmatter instead of skill.yaml, hyphenated names,
    # tool-neutral body. One folder per variant under dist/standard/.
    for variant, cfg in VARIANTS.items():
        guide_text = _guide_for(cfg, full_guide, generic)
        _build_standard_variant(variant, cfg, skill_md, guide_text, failures)
    return _report_result(failures)


_SONAR_MODE_BLOCK = """- **SonarQube mode:** when the repo shows SonarQube (sonar-project.properties,
  a Sonar CI step, SONAR_TOKEN/SONAR_HOST_URL, or a named Sonar project),
  also load [modules/sonar.md](modules/sonar.md): gate reading, repeat
  mining into local enforcement, and severity-drift checks.
"""

_HOUSE_MODE_BLOCK = """- **House mode:** when the repo adopts the ZhEaIsNsAaBn guide (adoption line,
  `ZhEaIsNsAaBn.*` packages, or `@zheaisnsaabn/*` npm packages), also load
  [modules/house-libraries.md](modules/house-libraries.md) for the
  package-map checks. Public installs without that module simply never
  enter house mode.
"""

_STANDARD_LEAK_TOKENS = ["muse.read", "custom-skills", "muse-only", "standard-only"]


def _guide_for(cfg: dict, full_guide: str, generic: str) -> str:
    return full_guide if cfg["guide"] == "full" else generic


def _prepare_skill_md(skill_md: str, keep: str, cfg: dict) -> str:
    md = strip_blocks(skill_md, keep)
    # Local-machine links (this workspace's connector docs) never ship:
    # keep the link text, drop the target.
    md = re.sub(r"\[([^\]]+)\]\([/~][^)]+\)", r"\1", md)
    return _prune_mode_blocks(md, cfg)


def _prune_mode_blocks(md: str, cfg: dict) -> str:
    if SONAR_MD not in cfg["modules"]:
        md = md.replace(_SONAR_MODE_BLOCK, "")
    if HOUSE_LIBRARIES_MD not in cfg["modules"]:
        md = md.replace(_HOUSE_MODE_BLOCK, "")
    return md


def _make_variant_dirs(root: pathlib.Path, cfg: dict) -> None:
    (root / "references").mkdir(parents=True)
    if cfg["modules"]:
        (root / "modules").mkdir()


def _copy_shared_files(root: pathlib.Path, cfg: dict, guide_text: str) -> None:
    for ref in CORE_REFERENCES:
        shutil.copy2(HERE / "references" / ref, root / "references" / ref)
    (root / "references" / STYLE_GUIDE_MD).write_text(guide_text, encoding="utf-8")
    for module in cfg["modules"]:
        shutil.copy2(HERE / "modules" / module, root / "modules" / module)


def _shipped_files(root: pathlib.Path) -> set:
    return {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}


def _check_links(label: str, md: str, shipped: set, failures: list) -> None:
    for link in re.findall(r"\]\(([^)]+)\)", md):
        if link.startswith(("http", "#")):
            continue
        if link not in shipped:
            failures.append(f"{label}: SKILL.md links missing file {link}")


def _check_guide_rules(variant: str, guide_text: str, failures: list) -> None:
    defined = set(re.findall(r"\*\*(S[TG]-[A-Z-]+\d+) \[", guide_text))
    referenced = set(re.findall(r"\((S[TG]-[A-Z-]+\d+)\)", guide_text))
    for missing in sorted(referenced - defined):
        failures.append(f"{variant}: guide references undefined rule {missing}")


def _check_house_tokens(label: str, root: pathlib.Path, failures: list) -> None:
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        _check_house_tokens_in_text(label, root, path, text, failures)


def _check_house_tokens_in_text(label: str, root: pathlib.Path, path: pathlib.Path, text: str, failures: list) -> None:
    for token in HOUSE_TOKENS:
        if token in text:
            failures.append(f"{label}: house token {token!r} in {path.relative_to(root)}")


def _check_generic_scrub(label: str, root: pathlib.Path, cfg: dict, failures: list) -> None:
    if cfg["guide"] != "generic":
        return
    _check_house_tokens(label, root, failures)


def _build_muse_variant(variant: str, cfg: dict, skill_md: str, guide_text: str, failures: list) -> None:
    root = DIST / variant / cfg["name"]
    _make_variant_dirs(root, cfg)
    identity = skill_yaml(cfg["name"], cfg["description"])
    _check_identity_yaml(variant, identity, cfg["name"], cfg["description"], failures)
    (root / "skill.yaml").write_text(identity, encoding="utf-8")
    md = _prepare_skill_md(skill_md, "muse", cfg)
    # The source names the base edition's install folder; each edition
    # ships its own folder name so installed paths resolve.
    md = md.replace("custom-skills/slopthreshold_review/", f"custom-skills/{cfg['name']}/")
    if "custom-skills/" in md and f"custom-skills/{cfg['name']}/" not in md:
        failures.append(f"{variant}: SKILL.md install path does not name its own folder")
    (root / SKILL_MD).write_text(md, encoding="utf-8")
    _copy_shared_files(root, cfg, guide_text)
    # Integrity: every linked file ships; scrubbed variants carry no house tokens.
    _check_links(variant, md, _shipped_files(root), failures)
    _check_guide_rules(variant, guide_text, failures)
    _check_generic_scrub(variant, root, cfg, failures)


def _validate_standard_identity(name: str, description: str, failures: list) -> None:
    if len(description) > 1024:
        failures.append(f"standard/{name}: description over 1024 chars")
    if not re.fullmatch(r"[a-z0-9-]{1,64}", name):
        failures.append(f"standard/{name}: invalid skill name")


def _check_standard_body(name: str, root: pathlib.Path, failures: list) -> None:
    body = (root / SKILL_MD).read_text(encoding="utf-8")
    for token in _STANDARD_LEAK_TOKENS:
        if token in body:
            failures.append(f"standard/{name}: Muse-specific token {token!r} leaked")


def _build_standard_variant(variant: str, cfg: dict, skill_md: str, guide_text: str, failures: list) -> None:
    name = STANDARD_NAMES[variant]
    root = DIST / "standard" / name
    _make_variant_dirs(root, cfg)
    md = _prepare_skill_md(skill_md, "standard", cfg)
    description = STANDARD_DESCRIPTIONS[variant]
    _validate_standard_identity(name, description, failures)
    frontmatter = f"---\nname: {name}\ndescription: {_yaml_block_scalar(description)}\nlicense: MIT\n---\n"
    _check_identity_yaml(f"standard/{name}", frontmatter, name, description, failures)
    (root / SKILL_MD).write_text(frontmatter + md.lstrip("\n"), encoding="utf-8")
    _copy_shared_files(root, cfg, guide_text)
    _check_links(f"standard/{name}", md, _shipped_files(root), failures)
    _check_standard_body(name, root, failures)
    _check_generic_scrub(f"standard/{name}", root, cfg, failures)


def _print_variant_counts() -> None:
    for variant in VARIANTS:
        files = sorted(str(p.relative_to(DIST / variant)) for p in (DIST / variant).rglob("*") if p.is_file())
        print(f"{variant}: {len(files)} files")


def _report_result(failures: list) -> int:
    if failures:
        for f in failures:
            print("FAIL", f)
        return 1
    _print_variant_counts()
    print("All variants built; scrub and link checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
