"""Review a guided lab-session JSONL log. Pure: no printing, no hardware.

A clean review means the log is complete and self-consistent. It never says
the motion was safe or accurate; that is the operator's physical review.
"""

from __future__ import annotations

import json
from pathlib import Path

from .faults import format_guidance, guidance_for
from .pacing import echo_lag
from .vendor_home import CLEAR
from .state import JOINTS

LAB_LED_STEPS = ("after_connect", "after_enable")
UNJOGGED_TOLERANCE = 20   # counts a non-jogged motor may drift before it is flagged

QUEUE_DROP_LAG = 51       # controller drops its queue at about this lag
LAG_WARNING_MIN = 45      # lag in [45, 51) warns without failing
CLEAR_GAP_LIMIT_MS = 20   # write after CLEAR should follow at once (rule from PR #266); host clock ticks every 15.6 ms


def read_rows(path: str | Path) -> list[dict]:
    """Read a UTF-8 JSONL file into a list of dicts, skipping blank lines."""
    rows = []
    for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{number}: invalid JSON") from exc
    return rows


def _row_problems(rows: list[dict]):
    """Problems one row can show by itself, and the rows grouped by jog number."""
    problems = []
    by_n: dict[int, dict[str, dict]] = {}
    for row in rows:
        if isinstance(row.get("n"), int):
            by_n.setdefault(row["n"], {})[row.get("type")] = row
        if row.get("type") == "session_failed":
            problems.append(f"session failed: {row.get('error')}")
        elif row.get("type") == "led_mismatch":
            problems.append(f"LED mismatch {row.get('step')}: {row.get('led')} reported "
                            f"{row.get('observed')}, software expected {row.get('expected')}")
        elif row.get("type") == "led_gate_failed":
            problems.append(f"LED gate failed: {row.get('reason')}")
        elif row.get("type") == "plan_complete":
            differences = [d for d in (row.get("count_differences") or {}).values()
                           if isinstance(d, int)]
            if row.get("answer") != "yes" or any(abs(d) > UNJOGGED_TOLERANCE
                                                 for d in differences):
                problems.append(f"plan to {row.get('name')}: arrival answer "
                                f"{row.get('answer')}, count differences "
                                f"{row.get('count_differences')}")
        elif row.get("type") == "counts_drift":
            problems.append(f"counts drift before a step: {row.get('differences')}")
        elif row.get("type") == "park" and not row.get("parked"):
            problems.append(f"the arm was not parked: {row.get('reason')}")
        elif row.get("type") == "park_stopped":
            problems.append("the park was stopped: the arm is not at home")
    return problems, by_n


def _missing_led_problems(rows: list[dict]) -> list[str]:
    seen_leds = {r.get("step") for r in rows if r.get("type") == "led_observation"}
    return [f"LED observation missing {step}" for step in LAB_LED_STEPS
            if step not in seen_leds]


def _review_jog(n: int, rows_n: dict[str, dict]):
    """One jog's problems and its table row (no row when the jog never started)."""
    problems = []
    confirmed = rows_n.get("jog_confirmed")
    if confirmed is None:
        failed = rows_n.get("jog_failed")
        if failed:
            problems.append(f"jog {n}: failed before motion: {failed.get('error')}")
        return problems, None
    if "after_jog" not in rows_n:
        reason = rows_n.get("jog_failed", {}).get("error")
        problems.append(f"jog {n}: failed: {reason}" if reason
                        else f"jog {n}: started but has no after_jog")
    result = rows_n.get("jog_result", {})
    planned = result.get("planned") or {}
    measured = result.get("measured") or {}
    for motor in JOINTS:
        if motor not in measured:
            continue
        value = measured[motor]
        if value is None:
            problems.append(f"jog {n}: {motor} count change is ambiguous")
        elif motor in planned:
            if planned[motor] * value < 0:
                problems.append(f"jog {n}: {motor} moved opposite to the plan")
        elif abs(value) > UNJOGGED_TOLERANCE:
            problems.append(f"jog {n}: {motor} moved {value} counts but was not jogged")
    observation = rows_n.get("jog_observation", {})
    return problems, {"n": n, "move": confirmed.get("move"), "how": confirmed.get("how"),
                      "planned": planned, "measured": measured,
                      "direction": observation.get("direction"),
                      "other_joint_moved": observation.get("other_joint_moved")}


def review_session_rows(rows: list[dict]) -> dict:
    session = next((r for r in rows if r.get("type") == "session"), None)
    problems = [] if session else ["missing session row"]
    row_problems, by_n = _row_problems(rows)
    problems += row_problems
    problems += _missing_led_problems(rows)
    jogs = []
    for n in sorted(by_n):
        jog_problems, jog = _review_jog(n, by_n[n])
        problems += jog_problems
        if jog:
            jogs.append(jog)
    declined = next((r.get("text") for r in rows if r.get("type") == "operator_declined"), None)
    return {"data_source": (session or {}).get("data_source", "unknown"),
            "robot_id": (session or {}).get("robot_id"),
            "jogs": jogs, "problems": sorted(set(problems)), "declined": declined}


def format_session_review(report: dict) -> str:
    source = str(report["data_source"]).upper()
    lines = [f"{source} lab session, robot {report['robot_id']}"]
    if source != "REAL":
        lines.append(f"{source} DATA: rehearsal logs, not evidence from the physical arm.")
    lines.append(f"{'#':>3}  {'move':<12} {'how':<7} {'planned':>9} {'measured':>9} "
                 f"{'observed':<9} other")
    for jog in report["jogs"]:
        motor = next(iter(jog["planned"]), None)
        planned = jog["planned"].get(motor, "-") if motor else "-"
        measured = jog["measured"].get(motor, "-") if motor else "-"
        lines.append(f"{jog['n']:>3}  {jog['move'] or '-':<12} {jog['how'] or '-':<7} "
                     f"{planned!s:>9} {measured!s:>9} {jog['direction'] or '-':<9} "
                     f"{jog['other_joint_moved'] or '-'}")
    if report["declined"]:
        lines.append(f"Declined: {report['declined']}")
    lines += [f"  - {problem}" for problem in report["problems"]]
    lines.append(f"LOG CHECK: {len(report['problems'])} problems (not a safety verdict)")
    return "\n".join(lines)


def _analyze_vendor_home_trace(rows: list[dict]) -> tuple[int | None, int, float | None]:
    """Return (trace_lag_max, clears, clear_gap_ms_max) across vendor_home motion_trace rows."""
    traces = [r for r in rows
              if r.get("event") == "motion_trace" and r.get("joint") in ("vendor_home", None)]
    if not traces:
        return None, 0, None
    trace_lag_max: int | None = None
    clears = 0
    clear_gap_ms_max: float | None = None
    for trace in traces:
        last_reply = b""
        pending_clear_ns: int | None = None
        for packet in trace.get("packets") or []:
            direction = packet.get("direction")
            raw = bytes.fromhex(packet["hex"])
            if direction == "in":
                last_reply = raw
            elif direction == "out":
                ts_ns = packet.get("host_monotonic_ns")
                if pending_clear_ns is not None and ts_ns is not None:
                    gap_ms = (ts_ns - pending_clear_ns) / 1_000_000
                    clear_gap_ms_max = (gap_ms if clear_gap_ms_max is None
                                        else max(clear_gap_ms_max, gap_ms))
                    pending_clear_ns = None
                lag = echo_lag(raw[0], last_reply) if raw else None
                if lag is not None:
                    trace_lag_max = lag if trace_lag_max is None else max(trace_lag_max, lag)
                if len(raw) > 4 and raw[4] == CLEAR:
                    clears += 1
                    pending_clear_ns = ts_ns
    return trace_lag_max, clears, clear_gap_ms_max


def home_run_report(rows: list[dict]) -> dict:
    """Summarize a saved arm.py Home run JSONL log into a health-check dict."""
    start = next((r for r in reversed(rows) if r.get("event") == "home_start"), None)
    outcome = next((r for r in reversed(rows)
                    if r.get("event") in ("home_complete", "home_failed")), None)
    if outcome is None:
        result = "no home"
        error = None
        seconds = None
        cycles = None
        complete_lag = None
    elif outcome.get("event") == "home_complete":
        result = "complete"
        error = None
        seconds = outcome.get("seconds")
        cycles = outcome.get("cycles")
        complete_lag = outcome.get("lag_max")
    else:
        result = "failed"
        error = outcome.get("error")
        seconds = outcome.get("seconds")
        cycles = outcome.get("cycles")
        complete_lag = None

    controller_version = start.get("controller_version") if start else None
    trace_lag_max, clears, clear_gap_ms_max = _analyze_vendor_home_trace(rows)
    lag_max = complete_lag if complete_lag is not None else trace_lag_max

    problems: list[str] = []
    if result == "failed":
        problems.append(f"home failed: {error}" if error else "home failed")
    elif result != "complete":
        problems.append("no home run found in log")

    if lag_max is not None:
        if lag_max >= QUEUE_DROP_LAG:
            problems.append(f"lag {lag_max} >= {QUEUE_DROP_LAG} "
                            f"(controller drops its queue at about {QUEUE_DROP_LAG})")
        elif lag_max >= LAG_WARNING_MIN:
            problems.append(f"warning: lag {lag_max} reached {LAG_WARNING_MIN}.."
                            f"{QUEUE_DROP_LAG - 1} (limit {QUEUE_DROP_LAG})")

    if clear_gap_ms_max is not None and clear_gap_ms_max > CLEAR_GAP_LIMIT_MS:
        problems.append(f"CLEAR gap {clear_gap_ms_max:.1f} ms > {CLEAR_GAP_LIMIT_MS} ms "
                        "(write after CLEAR should follow at once (rule from PR #266); "
                        "log clock has 15.6 ms resolution)")

    problems.extend(f"sync worker crashed: {row.get('error')}"
                    for row in rows if row.get("event") == "sync_worker_crashed")

    verdict = "PASS" if all(p.startswith("warning:") for p in problems) else "FAIL"
    return {
        "result": result,
        "error": error,
        "seconds": seconds,
        "cycles": cycles,
        "controller_version": controller_version,
        "lag_max": lag_max,
        "trace_lag_max": trace_lag_max,
        "clears": clears,
        "clear_gap_ms_max": clear_gap_ms_max,
        "problems": problems,
        "verdict": verdict,
    }


def _counts_text(expected: dict, measured: dict) -> str:
    """Expected/measured counts for each motor where either is nonzero."""
    motors = [m for m in expected if expected.get(m) or measured.get(m)]
    return ", ".join(f"{m} {expected.get(m)}/{measured.get(m)}" for m in motors)


def _jog_line(row: dict) -> str:
    what = f"Jog {row.get('joint')} {row.get('leg')}: {'ok' if row.get('ok') else 'FAILED'}"
    if row.get("error"):
        return f"{what} ({row['error']})"
    return f"{what}; counts expected/measured {_counts_text(row.get('expected') or {}, row.get('measured') or {})}"


def _stream_runs(rows: list[dict]) -> list[dict]:
    """One dict per stream_start: how the stream ended, and arm.py's stream_trial row after it."""
    runs: list[dict] = []
    for row in rows:
        event = row.get("event")
        if event == "stream_start":
            runs.append({"end": None, "error": None, "trial": None})
        elif runs and event in ("stream_complete", "stream_stopped", "stream_fault") and runs[-1]["end"] is None:
            runs[-1]["end"] = event
            runs[-1]["error"] = row.get("error") if event == "stream_fault" else row.get("reason")
        elif runs and event == "stream_trial":
            runs[-1]["trial"] = row
    return runs


def _stream_line(number: int, run: dict) -> str:
    end, trial = run["end"], run["trial"]
    if end == "stream_fault":
        return f"Stream {number}: FAULT: {run['error']}"
    if end == "stream_stopped":
        return f"Stream {number}: stopped ({run['error']})"
    if end is None:
        return f"Stream {number}: started, no end row"
    if trial is None:
        return f"Stream {number}: complete; no stream_trial row (log from before 2026-12-11 03:06 UTC, or stopped)"
    final = trial.get("final_counts_from_home") or {}
    speed = trial.get("speed_percent")
    speed = f"{speed:g}" if isinstance(speed, (int, float)) else speed
    return (f"Stream {number}: complete; trial {'PASSED' if trial.get('passed') else 'FAILED'} at "
            f"{speed}%, overshoot {trial.get('overshoot')}, other-motor travel "
            f"{trial.get('other_motor_travel')}, final counts from Home "
            + ", ".join(f"{m} {v}" for m, v in final.items()))


def arm_run_report(rows: list[dict]) -> dict:
    """home_run_report plus arm.py's jog_step rows, stream trials and session end, in one PASS/FAIL."""
    report = home_run_report(rows)
    motion_lines: list[str] = []
    problems: list[str] = []
    for row in rows:
        if row.get("event") == "jog_step":
            motion_lines.append(_jog_line(row))
            if not row.get("ok"):
                problems.append(f"jog {row.get('joint')} {row.get('leg')}: "
                                + (row.get("error") or "counts missed the vendor target"))
        elif str(row.get("event")).startswith("stream_refused"):
            far = row.get("counts_from_home")
            problems.append(f"{row['event']}: {far}" if far else row["event"])
    for number, run in enumerate(_stream_runs(rows), 1):
        motion_lines.append(_stream_line(number, run))
        if run["end"] in ("stream_fault", "stream_stopped", None):
            problems.append(f"stream {number}: {run['end'] or 'no end row'}: {run['error']}")
        elif run["trial"] is None:
            problems.append(f"warning: stream {number} has no stream_trial row: check the session end")
        elif not run["trial"].get("passed"):
            problems.append(f"stream {number}: trial did not pass")
    end = next((r for r in reversed(rows) if r.get("event") == "session_end"), None)
    if end is not None and end.get("outcome") != "declined" and end.get("error"):
        motion_lines.append(f"Session: {end.get('outcome')}: {end['error']}")
        problems.append(f"session {end.get('outcome')}: {end['error']}")
        report["error"] = report["error"] or end["error"]
    elif end is not None:
        motion_lines.append(f"Session: {end.get('outcome')}" + (f": {end['error']}" if end.get("error") else ""))
    report["motion_lines"] = motion_lines
    report["problems"] = report["problems"] + problems
    report["verdict"] = "PASS" if all(p.startswith("warning:") for p in report["problems"]) else "FAIL"
    return report


def format_home_run_report(report: dict) -> str:
    """Format a home_run_report dict as a short one-page text summary."""
    result = report.get("result") or "unknown"
    seconds = report.get("seconds")
    cycles = report.get("cycles")
    version = report.get("controller_version")

    summary = f"Home: {result}"
    if seconds is not None:
        sec_text = f"{seconds:.1f} s" if isinstance(seconds, (int, float)) else f"{seconds} s"
        summary += f" in {sec_text}"
    extras = []
    if cycles is not None:
        extras.append(f"{cycles} cycles")
    if version is not None:
        extras.append(f"controller v{version}")
    if extras:
        summary += (", " if seconds is not None else ": ") + ", ".join(extras)
    lines = [summary]

    lag_max = report.get("lag_max")
    if lag_max is not None:
        margin = QUEUE_DROP_LAG - lag_max
        lines.append(f"Lag max {lag_max} of {QUEUE_DROP_LAG} (margin {margin})")
    else:
        lines.append("Lag max: unknown")

    clears = report.get("clears", 0)
    clear_gap = report.get("clear_gap_ms_max")
    if clear_gap is not None:
        lines.append(f"CLEARs {clears}, longest gap to next write {clear_gap:.1f} ms")
    else:
        lines.append(f"CLEARs {clears}, longest gap to next write n/a")

    lines.extend(report.get("motion_lines") or [])
    lines.extend(report.get("problems") or [])
    lines.append(f"Verdict: {report.get('verdict', 'FAIL')}")

    error = report.get("error")
    if report.get("verdict") != "PASS" and error:
        lines.append(format_guidance(guidance_for(error)))
    return "\n".join(lines)
