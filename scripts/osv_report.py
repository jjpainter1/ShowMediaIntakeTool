"""Print an OSV-Scanner JSON report without failing the job on findings.

Every advisory is printed. Patch and minor upgrades that keep the build
and tests green belong in the lockfiles. Findings that remain are either
unfixed or need a semver-incompatible upgrade, and they do not fail CI.

Exit 1 only when the results file is missing or unreadable. A failed scan
must not look clean.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _fixed_versions(vulnerability: dict, package_name: str) -> list[str]:
    """Return fixed versions published for this package, if any."""
    found: list[str] = []
    for affected in vulnerability.get("affected") or []:
        package = affected.get("package") or {}
        name = str(package.get("name") or "")
        if name.lower() != package_name.lower():
            continue
        for version_range in affected.get("ranges") or []:
            for event in version_range.get("events") or []:
                fixed = event.get("fixed")
                if fixed:
                    text = str(fixed)
                    if text not in found:
                        found.append(text)
    return found


def findings_from_report(report: dict) -> list[dict]:
    """Flatten an OSV-Scanner JSON document into one record per advisory."""
    rows: list[dict] = []
    for result in report.get("results") or []:
        source = (result.get("source") or {}).get("path") or ""
        for package_result in result.get("packages") or []:
            package = package_result.get("package") or {}
            name = str(package.get("name") or "")
            version = str(package.get("version") or "")
            ecosystem = str(package.get("ecosystem") or "")
            for vulnerability in package_result.get("vulnerabilities") or []:
                vuln_id = str(vulnerability.get("id") or "")
                fixed = _fixed_versions(vulnerability, name)
                rows.append(
                    {
                        "id": vuln_id,
                        "ecosystem": ecosystem,
                        "name": name,
                        "version": version,
                        "fixed": fixed,
                        "source": source,
                    }
                )
    return rows


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: osv_report.py RESULTS.json", file=sys.stderr)
        return 1
    path = Path(argv[1])
    if not path.is_file() or path.stat().st_size == 0:
        print(f"OSV-Scanner did not write a results file at {path}.", file=sys.stderr)
        print("The scan failed, so this job fails instead of reporting a clean result.")
        return 1
    try:
        report = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(f"OSV-Scanner results are not valid JSON: {exc}", file=sys.stderr)
        return 1
    if not isinstance(report, dict):
        print("OSV-Scanner results are not a JSON object.", file=sys.stderr)
        return 1

    rows = findings_from_report(report)
    fixable = [row for row in rows if row["fixed"]]
    print(f"OSV findings: {len(rows)} advisory record(s); {len(fixable)} with a known fix.")
    if not rows:
        print("No vulnerabilities reported.")
        return 0
    for row in rows:
        state = "FIXABLE" if row["fixed"] else "UNFIXED"
        fixed = ", ".join(row["fixed"]) if row["fixed"] else "none"
        print(
            f"{state}  {row['id']}  {row['ecosystem']}/{row['name']}@{row['version']}"
            f"  fixed={fixed}  source={row['source']}"
        )
    print("Findings are reported and do not fail this job.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
