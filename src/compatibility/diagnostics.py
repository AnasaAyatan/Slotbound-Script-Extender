"""Shareable, read-only installation/update report; optional startup observation."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import check, live, probe, startup_trace
from .pe_metadata import PUBLIC_EXPORTS
from . import startup_capture

MODULE_NAMES = frozenset(("love.dll", "lua51.dll", "steam_api64.dll", "sdl2.dll"))
BLOCKERS = ("No verified game-side loading contract", "Offline session isolation unverified")


def fingerprint_delta(observed: dict, reviewed: dict) -> dict:
    """Compare only reviewed filenames; absent observations are not matches."""
    groups = {key: [] for key in ("matching", "changed", "missing", "unobserved")}
    for name in check.REQUIRED_FILES:
        if name not in observed:
            key = "unobserved"
        elif observed[name] is None:
            key = "missing"
        elif observed[name].lower() == reviewed[name].lower():
            key = "matching"
        else:
            key = "changed"
        groups[key].append(name)
    return groups


def update_report(evidence: dict, catalog: dict) -> dict:
    baseline = evidence.get("compatibility", {})
    status = baseline.get("status", "inspection_error")
    build_id = baseline.get("build_id")
    observed = (evidence.get("observed_fingerprints", {}) if status == "unknown_build"
                else baseline.get("fingerprints", {}))
    # Do not use partial evidence from a failed probe to compare releases.
    if evidence.get("status") != "probe_completed":
        observed = {}
    candidates = []
    for reviewed_id, entry in sorted(catalog.items()):
        delta = fingerprint_delta(observed, entry["sha256"])
        candidates.append({"reviewed_build": reviewed_id, **delta})
    candidates.sort(key=lambda item: (-len(item["matching"]), item["reviewed_build"]))
    # No arbitrary tie-break pretending the closest reviewed build is confirmed.
    best = [item for item in candidates if item["matching"] and
            len(item["matching"]) == len(candidates[0]["matching"])]
    return {
        "build_status": status, "build_id": build_id,
        "observed_fingerprints": {name: observed[name] for name in check.REQUIRED_FILES if name in observed},
        "reviewed_build_comparisons": candidates,
        "closest_reviewed_builds": [item["reviewed_build"] for item in best],
        "review_required": status != "baseline_match" or evidence.get("status") != "probe_completed",
        "automatic_catalog_enrollment": False,
    }


def public_engine(evidence: dict) -> dict:
    result = {}
    if evidence.get("status") != "probe_completed":
        return result
    for name in probe.PE_FILES:
        entry = evidence.get("pe_metadata", {}).get(name, {})
        if entry.get("status") != "read":
            result[name] = {"status": "unavailable"}
            continue
        result[name] = {
            "status": "read", "machine": entry["machine"], "format": entry["format"],
            "known_engine_imports": sorted({s.casefold() for s in entry["imported_modules"]
                                           if s.casefold() in MODULE_NAMES}),
            "public_api_exports": {api: bool(entry["public_api_exports"].get(api))
                                   for api in sorted(PUBLIC_EXPORTS.get(name.casefold(), ()))},
        }
    return result


def public_live(report: dict) -> dict:
    # Suppress process identity, start times, full paths and raw exception text.
    return {"status": report["status"],
            "modules_observed": sorted(set(report.get("modules", {})) & set(live.REQUIRED_MODULES)),
            "session_isolation_verified": False, "in_memory_code_verified": False}


def collect(manifest: Path, *, catalog_path: Path = check.DEFAULT_CATALOG,
            observe_live: bool = False, collect_probe=probe.inspect_installation,
            collect_live=live.inspect_live) -> tuple[dict, dict]:
    evidence = collect_probe(manifest, catalog_path)
    update = update_report(evidence, check.load_catalog(catalog_path))
    report = {
        "schema_version": 1, "appid": check.APP_ID,
        "status": "diagnostic_completed" if evidence.get("status") == "probe_completed" else "diagnostic_incomplete",
        "runtime_allowed": False, "loader_verified": False,
        "session_isolation_verified": False,
        "update": update, "engine_metadata": public_engine(evidence),
        "visible_entrypoint_candidates": {key: val for key, val in evidence.get("visible_candidates", {}).items()
                                          if key in probe.CANDIDATES and evidence.get("status") == "probe_completed"},
        "live": {"status": "not_requested"}, "startup": {"status": "not_requested"},
        "blockers": list(BLOCKERS),
    }
    if observe_live:
        if report["status"] == "diagnostic_completed" and update["build_status"] == "baseline_match":
            observed = collect_live(manifest, catalog_path)
            if observed.get("compatibility") != evidence["compatibility"]:
                report["live"] = {"status": "baseline_changed"}
                report["status"] = "diagnostic_incomplete"
            else:
                report["live"] = public_live(observed)
        else:
            report["live"] = {"status": "not_attempted_unreviewed_build"}
    return report, evidence


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, help="Explicit Steam appmanifest if discovery is ambiguous")
    parser.add_argument("--live", action="store_true", help="Read-only inventory of an already-running game")
    parser.add_argument("--capture-startup", action="store_true",
                        help="Opt-in Windows Process Monitor startup capture; prompts for consent")
    parser.add_argument("--capture-seconds", type=int, default=20, choices=range(10, 61),
                        metavar="10-60", help="Startup window in seconds (default 20)")
    parser.add_argument("--procmon-archive", type=Path,
                        help="Use a locally downloaded official Microsoft ZIP for startup capture")
    parser.add_argument("--trace-csv", type=Path, help="Analyze a local Process Monitor CSV instead of recording")
    parser.add_argument("--before", type=Path, help="Private pre-capture baseline JSON with --trace-csv")
    args = parser.parse_args()
    if args.capture_startup and (args.trace_csv or args.live):
        parser.error("--capture-startup includes a live check; do not combine with --live or --trace-csv")
    if args.procmon_archive and not args.capture_startup:
        parser.error("--procmon-archive requires --capture-startup")
    if bool(args.trace_csv) != bool(args.before):
        parser.error("--trace-csv and --before must be supplied together")
    try:
        found = [args.manifest] if args.manifest else check.discover_manifests(check.registered_steam_roots())
        if len(found) != 1:
            raise ValueError("Expected exactly one Steam appmanifest; specify --manifest")
        manifest = found[0]
        report, evidence = collect(manifest, observe_live=args.live)
        if args.capture_startup or args.trace_csv:
            baseline = evidence.get("compatibility", {})
            if report["status"] != "diagnostic_completed" or baseline.get("status") != "baseline_match":
                report["startup"] = {"status": "not_attempted_unreviewed_build"}
            elif args.trace_csv:
                before = json.loads(startup_trace.read_bounded(args.before, check.MAX_METADATA_BYTES).decode("utf-8-sig"))
                startup_trace.compare_baseline(before, baseline)
                events = startup_capture.filter_csv(args.trace_csv)
                after = check.inspect(manifest)
                startup_trace.compare_baseline(baseline, after)
                report["startup"] = startup_trace.analyze_csv(events, baseline["game_directory"])
                report["startup"].update(build_id=baseline["build_id"], before_after_baseline_match=True)
            else:
                try:
                    report["startup"] = startup_capture.run_capture(
                        manifest, baseline, seconds=args.capture_seconds, local_archive=args.procmon_archive)
                except startup_capture.CaptureError as exc:
                    report["startup"] = {"status": "capture_refused", **exc.public_fields()}
                if report["startup"]["status"] in ("candidate_lookups_observed", "no_candidate_lookups_observed", "trace_incomplete"):
                    observed = live.inspect_live(manifest)
                    report["live"] = (public_live(observed) if observed.get("compatibility") == baseline
                                      else {"status": "baseline_changed"})
                    if report["live"]["status"] == "baseline_changed":
                        report["status"] = "diagnostic_incomplete"
        print(json.dumps(report, indent=2, ensure_ascii=True))
        startup_ok = report["startup"]["status"] in ("not_requested", "candidate_lookups_observed",
                                                       "no_candidate_lookups_observed")
        live_ok = report["live"]["status"] in ("not_requested", "live_baseline_match")
        return 0 if (report["status"] == "diagnostic_completed" and
                     not report["update"]["review_required"] and startup_ok and live_ok) else 2
    except startup_capture.CaptureError as exc:
        print(json.dumps({"status": "diagnostic_incomplete", "runtime_allowed": False,
                          "loader_verified": False, **exc.public_fields()}, indent=2))
    except (OSError, RuntimeError, TypeError, ValueError, KeyError):
        print(json.dumps({"status": "diagnostic_incomplete", "runtime_allowed": False,
                          "loader_verified": False, "reason": "Check installation, trace format and baseline; no runtime authorized."}, indent=2))
    return 2


if __name__ == "__main__":
    sys.exit(main())
