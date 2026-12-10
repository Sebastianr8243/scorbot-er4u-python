"""Is a recorded LeRobot dataset fit for training? Read-only; never opens USB or moves the arm.

    python scripts/dataset_audit.py DATASET_ROOT [--repo-id local/NAME] [--record-log RECORD.log] [--json]

Four checks per episode, each PASS, WARN or n/a (no data to judge):

  time     LeRobot 0.7.0 stamps ``timestamp = frame_index / fps`` and stores no wall time, so a slow loop step
           squeezes time silently. Wall time comes from the record run's own console output (``--record-log``,
           e.g. ``lerobot-record ... *> record.log``): CycleTimer's ``Cadence (episode N): ... T ticks, S s
           measured`` line. Without it this check is n/a.
  action   the recorded action against the measured ``observation.state`` k frames later, per joint that moved:
           the best lag k and the mean error there. Frame t's state is read before frame t's action is sent,
           so a perfect follower shows lag 1. The gripper is skipped (a percent, moved by a blocking vendor move).
  clamp    frames whose clamp column (any feature with "clamp" in its name) is nonzero. Without one, the
           count from ``python -m lerobot_robot_scorbot.record``'s ``scorbot: episode N: K clamped frames``
           line in ``--record-log``; n/a when neither exists.
  stall    the worst loop step from the same Cadence line, and the frames where the gripper action changed
           (``PolicyArm.set_gripper`` blocks the loop for a vendor gripper move).

Exit 0 when nothing warns, 1 when something does, 2 when the dataset cannot be read.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

TIME_SQUEEZE_MAX = 0.05   # wall time over frame time; past 5% a policy learns motion faster than the arm made it
TICKS_SLACK = 1           # Cadence ticks may differ from frames by one (the tick that ended the episode)
LAG_SEARCH_FRAMES = 5     # lags tried 0..5; at 10 fps half a second, longer than any follow we have seen
LAG_MAX_FRAMES = 2        # state t is read before action t is sent, so lag 1 is perfect; the sim follower shows 2
ERROR_MAX_DEG = 0.5       # mean |action - later state| at the best lag; one STEP_MAX_DEG step per frame
MOVED_DEG = 1.0           # a joint whose action spans less than this did not move; its lag means nothing
CLAMP_SHARE_MAX = 0.10    # past 10% of frames clamped, the data teaches the step guard more than the operator
STALL_FRAMES = 2.0        # one loop step longer than two frame periods drops frames from the wall clock

CADENCE = re.compile(r"Cadence \(episode (\d+)\): .*?(\d+) ticks?, ([\d.]+) s measured"
                     r"(?: · (\d+)/(\d+) ticks over .*?worst ([\d.]+) ms\))?")
CLAMPS = re.compile(r"scorbot: episode (\d+): (\d+) clamped frames")
GRIPPER_SUFFIX = "gripper.pos"


def parse_cadence(text: str) -> dict[int, dict]:
    """``{episode: {ticks, measured_s, worst_ms}}`` from lerobot-record's console output (0.7.0 CycleTimer)."""
    out = {}
    for m in CADENCE.finditer(text):
        out[int(m.group(1))] = {"ticks": int(m.group(2)), "measured_s": float(m.group(3)),
                                "worst_ms": float(m.group(6)) if m.group(6) else None}
    return out


def parse_clamps(text: str) -> dict[int, int]:
    """``{episode: clamped frames}`` from the record wrapper's lines; a re-recorded episode's last line wins."""
    return {int(m.group(1)): int(m.group(2)) for m in CLAMPS.finditer(text)}


def _check(status: str, detail: str, **values) -> dict:
    return {"status": status, "detail": detail, **values}


def check_time(frames: int, fps: float, cadence: dict | None) -> dict:
    if cadence is None:
        return _check("n/a", "no wall time: the dataset stores only frame_index/fps; pass --record-log")
    dataset_s = (frames - 1) / fps
    wall_s = cadence["measured_s"]
    squeeze = wall_s / dataset_s - 1 if dataset_s > 0 else 0.0
    detail = f"{frames} frames = {dataset_s:.1f} s, wall {wall_s:.1f} s ({squeeze:+.0%})"
    if abs(cadence["ticks"] - frames) > TICKS_SLACK:
        return _check("WARN", f"log has {cadence['ticks']} ticks for {frames} frames: another run's log?",
                      squeeze=squeeze)
    return _check("WARN" if squeeze > TIME_SQUEEZE_MAX else "PASS", detail, squeeze=squeeze)


def joint_lag(action: list[float], state: list[float]) -> tuple[int, float]:
    """(lag, mean error) for the lag in 0..LAG_SEARCH_FRAMES whose mean |action[t] - state[t+lag]| is least."""
    best = (0, float("inf"))
    for lag in range(min(LAG_SEARCH_FRAMES, len(action) - 1) + 1):
        pairs = list(zip(action[:len(action) - lag], state[lag:]))
        err = sum(abs(a - s) for a, s in pairs) / len(pairs)
        if err < best[1] - 1e-9:
            best = (lag, err)
    return best


def check_action(names: list[str], action: list[list[float]], state: list[list[float]]) -> dict:
    joints, problems = {}, []
    for j, name in enumerate(names):
        a = [row[j] for row in action]
        if name.endswith(GRIPPER_SUFFIX) or len(a) < 2 or max(a) - min(a) < MOVED_DEG:
            continue
        lag, err = joint_lag(a, [row[j] for row in state])
        joints[name] = {"lag_frames": lag, "error_deg": round(err, 3)}
        if lag > LAG_MAX_FRAMES or err > ERROR_MAX_DEG:
            problems.append(name)
    if not joints:
        return _check("n/a", "no joint moved", joints=joints)
    detail = ", ".join(f"{n.removesuffix('.pos')} lag {v['lag_frames']} err {v['error_deg']:.2f}"
                       for n, v in joints.items())
    return _check("WARN" if problems else "PASS", detail, joints=joints)


def check_clamp(clamped: list[float] | None, frames_total: int = 0, logged: int | None = None) -> dict:
    if clamped is None:
        if logged is None:
            return _check("n/a", "no clamp column in the dataset and no clamp line in the record log")
        share = logged / frames_total if frames_total else 0.0
        return _check("WARN" if share > CLAMP_SHARE_MAX else "PASS",
                      f"{logged}/{frames_total} frames clamped (record log)")
    frames = [i for i, c in enumerate(clamped) if c]
    share = len(frames) / len(clamped) if clamped else 0.0
    return _check("WARN" if share > CLAMP_SHARE_MAX else "PASS",
                  f"{len(frames)}/{len(clamped)} frames clamped", frames=frames)


def check_stall(names: list[str], action: list[list[float]], fps: float, cadence: dict | None) -> dict:
    g = next((j for j, n in enumerate(names) if n.endswith(GRIPPER_SUFFIX)), None)
    changes = [] if g is None else [t for t in range(1, len(action)) if action[t][g] != action[t - 1][g]]
    where = f"gripper changes at frames {changes}" if changes else "no gripper change"
    worst = cadence.get("worst_ms") if cadence else None
    if worst is None:
        return _check("n/a", f"no loop timing; {where}", gripper_frames=changes)
    limit_ms = STALL_FRAMES * 1000 / fps
    return _check("WARN" if worst > limit_ms else "PASS", f"worst step {worst:.0f} ms; {where}",
                  gripper_frames=changes, worst_ms=worst)


def audit(episodes: list[dict], fps: float, cadence: dict[int, dict] | None = None,
          clamps: dict[int, int] | None = None) -> dict:
    """Pure. ``episodes``: ``{index, names, action, state, clamped}`` with per-frame lists; ``clamps`` the
    record log's per-episode clamp counts (used when ``clamped`` is None). Returns the report."""
    cadence, clamps = cadence or {}, clamps or {}
    rows = []
    for ep in episodes:
        c = cadence.get(ep["index"])
        rows.append({"episode": ep["index"], "frames": len(ep["action"]), "checks": {
            "time": check_time(len(ep["action"]), fps, c),
            "action": check_action(ep["names"], ep["action"], ep["state"]),
            "clamp": check_clamp(ep.get("clamped"), len(ep["action"]), clamps.get(ep["index"])),
            "stall": check_stall(ep["names"], ep["action"], fps, c),
        }})
    warn = any(ch["status"] == "WARN" for r in rows for ch in r["checks"].values())
    return {"fps": fps, "episodes": rows, "verdict": "WARN" if warn else "PASS"}


def format_report(report: dict) -> str:
    lines = [f"Dataset audit at {report['fps']:g} fps: {report['verdict']}",
             f"{'ep':>3} {'frames':>6}  {'check':<6} {'result':<5} detail"]
    for r in report["episodes"]:
        for i, (name, ch) in enumerate(r["checks"].items()):
            head = f"{r['episode']:>3} {r['frames']:>6}" if i == 0 else " " * 10
            lines.append(f"{head}  {name:<6} {ch['status']:<5} {ch['detail']}")
    return "\n".join(lines)


def load_episodes(root: str, repo_id: str) -> tuple[list[dict], float]:
    """Episodes of a local dataset through LeRobot's own loader (needs ``lerobot[dataset]``). Read-only."""
    from lerobot.datasets.lerobot_dataset import LeRobotDataset

    ds = LeRobotDataset(repo_id, root=root)
    names = list(ds.features["action"]["names"])
    clamp_key = next((k for k in ds.features if "clamp" in k), None)
    h = ds.hf_dataset
    cols = {k: h[k] for k in ("episode_index", "action", "observation.state")}
    clamp_col = h[clamp_key] if clamp_key else None
    by_ep: dict[int, dict] = {}
    for i, e in enumerate(cols["episode_index"]):
        e = int(e)
        ep = by_ep.setdefault(e, {"index": e, "names": names, "action": [], "state": [],
                                  "clamped": [] if clamp_col is not None else None})
        ep["action"].append([float(v) for v in cols["action"][i]])
        ep["state"].append([float(v) for v in cols["observation.state"][i]])
        if clamp_col is not None:
            value = clamp_col[i]
            ep["clamped"].append(float(sum(value) if hasattr(value, "__len__") else value))
    return [by_ep[e] for e in sorted(by_ep)], float(ds.fps)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Is a recorded LeRobot dataset fit for training? Read-only.")
    parser.add_argument("root", help="the dataset folder (lerobot-record's --dataset.root)")
    parser.add_argument("--repo-id", default="local/audit", help="any name; only the root is read")
    parser.add_argument("--record-log", help="lerobot-record's console output, for wall time, stalls and clamps")
    parser.add_argument("--json", action="store_true", help="print the report as JSON")
    args = parser.parse_args(argv)
    try:
        episodes, fps = load_episodes(args.root, args.repo_id)
    except Exception as e:     # missing lerobot, wrong folder, unreadable files: one line, not a traceback
        print(f"cannot read the dataset at {args.root}: {e}", file=sys.stderr)
        return 2
    log = Path(args.record_log).read_text(encoding="utf-8", errors="replace") if args.record_log else None
    report = audit(episodes, fps, parse_cadence(log) if log else None, parse_clamps(log) if log else None)
    print(json.dumps(report, indent=1) if args.json else format_report(report))
    return 0 if report["verdict"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
