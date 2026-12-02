#!/usr/bin/env python3
"""Assemble the three installable variants of the stack_code_review skill.

One source tree, three distributions - no hand-maintained copies:

  dist/v1-public/  Core only: stack references + generic guide (no SonarQube
                   module, no house library checks). For any .NET/frontend repo.
  dist/v2-sonar/   Core + SonarQube module + generic guide.
  dist/v3-full/    Core + SonarQube module + house libraries module + the
                   full guide with the ZhEaIsNsAaBn package map.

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


def skill_yaml(name: str, description: str) -> str:
    return f"name: {name}\ndescription: {description}\n"


VARIANTS = {
    "v1-public": {
        "name": "stack_code_review",
        "description": "Review .NET (incl. .NET MAUI), Angular, React, React Native and Astro code with a tiered style guide (REQUIRED/DEFAULT rules, OVERRIDE/BYPASS tags), a third-party health gate, and judgment-only findings that never re-report what analyzers and linters already catch.",
        "modules": [],
        "guide": "generic",
    },
    "v2-sonar": {
        "name": "stack_code_review_sonar",
        "description": "Review .NET (incl. .NET MAUI), Angular, React, React Native and Astro code with a tiered style guide, a third-party health gate, and SonarQube awareness: gate reading, repeat mining into local enforcement, and severity-drift checks - without re-reporting what Sonar already owns.",
        "modules": ["sonar.md"],
        "guide": "generic",
    },
    "v3-full": {
        "name": "stack_code_review_full",
        "description": "Full house edition (ZhEaIsNsAaBn SlopThreshold): review .NET (incl. .NET MAUI), Angular, React, React Native and Astro code against the ZhEaIsNsAaBn Generalized Style Guide with its library package map, SonarQube repeat mining, and judgment-only findings.",
        "modules": ["sonar.md", "house-libraries.md"],
        "guide": "full",
    },
}

CORE_REFERENCES = ["dotnet.md", "infra.md", "angular.md", "react.md", "react-native.md", "astro.md", "seo.md", "ai-readiness.md"]
HOUSE_TOKENS = ["ZhEaIsNsAaBn", "zheaisnsaabn", "--zh-"]


def strip_blocks(md: str, keep: str) -> str:
    """keep='muse' drops standard-only blocks; keep='standard' drops muse-only blocks."""
    drop = "standard-only" if keep == "muse" else "muse-only"
    md = re.sub(rf"<!-- {drop} -->.*?<!-- /{drop} -->\n?", "", md, flags=re.S)
    md = re.sub(r"<!-- /?(?:muse-only|standard-only) -->\n?", "", md)
    return md


STANDARD_NAMES = {
    "v1-public": "stack-code-review",
    "v2-sonar": "stack-code-review-sonar",
    "v3-full": "stack-code-review-full",
}

STANDARD_DESCRIPTIONS = {
    "v1-public": "Senior-level code review for .NET (including .NET MAUI), Angular, React, React Native and Astro. Use when reviewing code, diffs or pull requests: applies a tiered style guide with REQUIRED/DEFAULT rules and OVERRIDE/BYPASS tags, a third-party package health gate, and judgment-only findings that never re-report what analyzers and linters already catch.",
    "v2-sonar": "Senior-level code review for .NET (including .NET MAUI), Angular, React, React Native and Astro, with SonarQube awareness. Use when reviewing code, diffs or pull requests in a repo that uses SonarQube: tiered style guide with OVERRIDE/BYPASS tags, package health gate, Sonar gate reading, repeat mining into local enforcement, and severity-drift checks.",
    "v3-full": "Full house edition of the stack code review skill, part of ZhEaIsNsAaBn SlopThreshold: .NET (including .NET MAUI), Angular, React, React Native and Astro reviews against the ZhEaIsNsAaBn Generalized Style Guide with its library package map, SonarQube repeat mining, and judgment-only findings. Use when reviewing code in ZhEaIsNsAaBn-adopting repositories.",
}


def build() -> int:
    full_guide = (HERE / "references" / "style-guide.md").read_text(encoding="utf-8")
    generic = generic_guide(full_guide)
    skill_md = (HERE / "SKILL.md").read_text(encoding="utf-8")
    failures = []

    if DIST.exists():
        shutil.rmtree(DIST)
    for variant, cfg in VARIANTS.items():
        root = DIST / variant / cfg["name"]
        (root / "references").mkdir(parents=True)
        if cfg["modules"]:
            (root / "modules").mkdir()
        (root / "skill.yaml").write_text(skill_yaml(cfg["name"], cfg["description"]), encoding="utf-8")

        md = strip_blocks(skill_md, "muse")
        # Local-machine links (this workspace's connector docs) never ship:
        # keep the link text, drop the target.
        md = re.sub(r"\[([^\]]+)\]\((?:/|~)[^)]+\)", r"\1", md)
        if "sonar.md" not in cfg["modules"]:
            md = md.replace("""- **SonarQube mode:** when the repo shows SonarQube (sonar-project.properties,
  a Sonar CI step, SONAR_TOKEN/SONAR_HOST_URL, or a named Sonar project),
  also load [modules/sonar.md](modules/sonar.md): gate reading, repeat
  mining into local enforcement, and severity-drift checks.
""", "")
        if "house-libraries.md" not in cfg["modules"]:
            md = md.replace("""- **House mode:** when the repo adopts the ZhEaIsNsAaBn guide (adoption line,
  `ZhEaIsNsAaBn.*` packages, or `@zheaisnsaabn/*` npm packages), also load
  [modules/house-libraries.md](modules/house-libraries.md) for the
  package-map checks. Public installs without that module simply never
  enter house mode.
""", "")
        (root / "SKILL.md").write_text(md, encoding="utf-8")

        for ref in CORE_REFERENCES:
            shutil.copy2(HERE / "references" / ref, root / "references" / ref)
        guide_text = full_guide if cfg["guide"] == "full" else generic
        (root / "references" / "style-guide.md").write_text(guide_text, encoding="utf-8")
        for module in cfg["modules"]:
            shutil.copy2(HERE / "modules" / module, root / "modules" / module)

        # Integrity: every linked file ships; scrubbed variants carry no house tokens.
        shipped = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
        for link in re.findall(r"\]\(([^)]+)\)", md):
            if link.startswith(("http", "#")):
                continue
            if link not in shipped:
                failures.append(f"{variant}: SKILL.md links missing file {link}")
        defined = set(re.findall(r"\*\*((?:ST|SG)-[A-Z-]+\d+) \[", guide_text))
        referenced = set(re.findall(r"\(((?:ST|SG)-[A-Z-]+\d+)\)", guide_text))
        for missing in sorted(referenced - defined):
            failures.append(f"{variant}: guide references undefined rule {missing}")
        if cfg["guide"] == "generic":
            for path in root.rglob("*"):
                if path.is_file():
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    for token in HOUSE_TOKENS:
                        if token in text:
                            failures.append(f"{variant}: house token {token!r} in {path.relative_to(root)}")

    # Standard-format variants (Agent Skills spec, agentskills.io): same
    # content, YAML frontmatter instead of skill.yaml, hyphenated names,
    # tool-neutral body. One folder per variant under dist/standard/.
    for variant, cfg in VARIANTS.items():
        name = STANDARD_NAMES[variant]
        root = DIST / "standard" / name
        (root / "references").mkdir(parents=True)
        if cfg["modules"]:
            (root / "modules").mkdir()
        md = strip_blocks(skill_md, "standard")
        md = re.sub(r"\[([^\]]+)\]\((?:/|~)[^)]+\)", r"\1", md)
        if "sonar.md" not in cfg["modules"]:
            md = md.replace("""- **SonarQube mode:** when the repo shows SonarQube (sonar-project.properties,
  a Sonar CI step, SONAR_TOKEN/SONAR_HOST_URL, or a named Sonar project),
  also load [modules/sonar.md](modules/sonar.md): gate reading, repeat
  mining into local enforcement, and severity-drift checks.
""", "")
        if "house-libraries.md" not in cfg["modules"]:
            md = md.replace("""- **House mode:** when the repo adopts the ZhEaIsNsAaBn guide (adoption line,
  `ZhEaIsNsAaBn.*` packages, or `@zheaisnsaabn/*` npm packages), also load
  [modules/house-libraries.md](modules/house-libraries.md) for the
  package-map checks. Public installs without that module simply never
  enter house mode.
""", "")
        description = STANDARD_DESCRIPTIONS[variant]
        if len(description) > 1024:
            failures.append(f"standard/{name}: description over 1024 chars")
        if not re.fullmatch(r"[a-z0-9-]{1,64}", name):
            failures.append(f"standard/{name}: invalid skill name")
        frontmatter = f"---\nname: {name}\ndescription: {description}\nlicense: MIT\n---\n"
        (root / "SKILL.md").write_text(frontmatter + md.lstrip("\n"), encoding="utf-8")
        for ref in CORE_REFERENCES:
            shutil.copy2(HERE / "references" / ref, root / "references" / ref)
        guide_text = full_guide if cfg["guide"] == "full" else generic
        (root / "references" / "style-guide.md").write_text(guide_text, encoding="utf-8")
        for module in cfg["modules"]:
            shutil.copy2(HERE / "modules" / module, root / "modules" / module)
        shipped = {str(p.relative_to(root)) for p in root.rglob("*") if p.is_file()}
        for link in re.findall(r"\]\(([^)]+)\)", md):
            if link.startswith(("http", "#")):
                continue
            if link not in shipped:
                failures.append(f"standard/{name}: SKILL.md links missing file {link}")
        body = (root / "SKILL.md").read_text(encoding="utf-8")
        for token in ["muse.read", "custom-skills", "muse-only", "standard-only"]:
            if token in body:
                failures.append(f"standard/{name}: Muse-specific token {token!r} leaked")
        if cfg["guide"] == "generic":
            for path in root.rglob("*"):
                if path.is_file():
                    text = path.read_text(encoding="utf-8", errors="ignore")
                    for token in HOUSE_TOKENS:
                        if token in text:
                            failures.append(f"standard/{name}: house token {token!r} in {path.relative_to(root)}")

    if failures:
        for f in failures:
            print("FAIL", f)
        return 1
    for variant, cfg in VARIANTS.items():
        files = sorted(str(p.relative_to(DIST / variant)) for p in (DIST / variant).rglob("*") if p.is_file())
        print(f"{variant}: {len(files)} files")
    print("All variants built; scrub and link checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(build())
