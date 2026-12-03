"""Manual PDF export of the BuildReports summary (zh pdf).

Renders the publisher manifest (gate, per-report status, coverage) plus the
security summary into a single PDF. Manual/on-demand only; reportlab is an
optional dependency (pip install reportlab) so the rest of the toolchain
never needs it.
"""
import json
import pathlib

from safe_paths import read_text_under, resolve_under


def render_pdf(manifest, security_md, out_path):
    try:
        from reportlab.lib import colors
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.platypus import (Paragraph, SimpleDocTemplate, Spacer,
                                        Table, TableStyle)
    except ImportError as exc:
        raise RuntimeError(
            "reportlab is not installed; run: pip install reportlab") from exc
    project = manifest.get("project", {})
    styles = getSampleStyleSheet()
    story = [
        Paragraph(f"{project.get('name', 'Project')} - build report", styles["Title"]),
        Paragraph(
            f"Version {project.get('version', '?')} | branch {project.get('branch', '?')} "
            f"| commit {(project.get('commit') or '')[:12]} | status {project.get('status', '?')}",
            styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    rows = [["Report", "Status", "Summary"]]
    for rep in manifest.get("reports", []):
        rows.append([rep.get("title", rep.get("slug", "")),
                     rep.get("status", ""),
                     (rep.get("summary") or "")[:90]])
    table = Table(rows, colWidths=[62 * mm, 22 * mm, 86 * mm], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#1E1926")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.HexColor("#F5EFE8")),
        ("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#999999")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
    ]))
    story.append(table)
    coverage = manifest.get("coverage") or {}
    if coverage.get("percent") is not None:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(
            f"Coverage: {coverage['percent']}% (threshold {coverage.get('threshold', '?')}%)",
            styles["Normal"]))
    if security_md:
        story.append(Spacer(1, 6 * mm))
        story.append(Paragraph("Security", styles["Heading1"]))
        for line in security_md.splitlines():
            text = line.strip().lstrip("#").strip().replace("**", "")
            if not text or text.startswith("|"):
                continue
            story.append(Paragraph(text.replace("&", "&amp;")[:220], styles["Normal"]))
    doc = SimpleDocTemplate(str(out_path), pagesize=A4,
                            title=f"{project.get('name', 'Project')} build report")
    doc.build(story)
    return pathlib.Path(out_path)


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", required=True, help="publisher manifest.json")
    parser.add_argument("--security-md", default=None)
    parser.add_argument("--out", default="artifacts/build-report.pdf")
    args = parser.parse_args(argv)
    manifest = json.loads(read_text_under(args.manifest, pathlib.Path.cwd()))
    security_md = ""
    if args.security_md:
        security_path = resolve_under(args.security_md, pathlib.Path.cwd())
        if security_path.is_file():
            security_md = security_path.read_text(encoding="utf-8")
    out = resolve_under(args.out, pathlib.Path.cwd())
    out.parent.mkdir(parents=True, exist_ok=True)
    render_pdf(manifest, security_md, out)
    print(f"PDF written: {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
