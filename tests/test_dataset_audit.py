"""scripts/dataset_audit.py on synthetic episodes with known answers. No lerobot, no USB, no arm."""

import contextlib
import io
import unittest
from unittest import mock

from scripts import dataset_audit as audit

NAMES = ["base.pos", "shoulder.pos", "elbow.pos", "pitch.pos", "roll.pos", "gripper.pos"]
FPS = 10
FRAMES = 51


def episode(lag=1, gripper_at=None, clamped=None, index=0):
    """Base ramps 0.5 degree a frame; the state reaches each action ``lag`` frames later."""
    action = [[min(0.5 * (t + 1), 10.0), 0, 0, 0, 0, 100.0 if gripper_at is not None and t >= gripper_at else 0.0]
              for t in range(FRAMES)]
    state = [[action[max(t - lag, 0)][0] if t >= lag else 0.0, 0, 0, 0, 0, action[t][5]] for t in range(FRAMES)]
    return {"index": index, "names": NAMES, "action": action, "state": state, "clamped": clamped}


def cadence_line(episode_index=0, ticks=FRAMES, measured_s=5.0, worst_ms=40.0):
    return (f"INFO 2026-12-10 00:58:07 le_timer.py:570 Cadence (episode {episode_index}): 9.98 Hz vs 10 Hz "
            f"target · {ticks} ticks, {measured_s:.1f} s measured · 0/50 ticks over the 100.0 ms budget "
            f"(work mean 22.9 ms, worst {worst_ms:.1f} ms)\n")


def statuses(report, ep=0):
    return {name: ch["status"] for name, ch in report["episodes"][ep]["checks"].items()}


class Audit(unittest.TestCase):
    def test_clean_episode_passes_every_check_it_can_judge(self):
        report = audit.audit([episode(lag=1, clamped=[0] * FRAMES)], FPS, audit.parse_cadence(cadence_line()))
        self.assertEqual(statuses(report), {"time": "PASS", "action": "PASS", "clamp": "PASS", "stall": "PASS"})
        self.assertEqual(report["verdict"], "PASS")
        self.assertEqual(report["episodes"][0]["checks"]["action"]["joints"]["base.pos"]["lag_frames"], 1)

    def test_squeezed_time_warns(self):
        # 51 frames claim 5.0 s, the loop took 6.0 s: a slow step squeezed time
        report = audit.audit([episode()], FPS, audit.parse_cadence(cadence_line(measured_s=6.0)))
        self.assertEqual(statuses(report)["time"], "WARN")
        self.assertEqual(report["verdict"], "WARN")

    def test_log_from_another_run_warns(self):
        report = audit.audit([episode()], FPS, audit.parse_cadence(cadence_line(ticks=80)))
        self.assertIn("another run", report["episodes"][0]["checks"]["time"]["detail"])
        self.assertEqual(statuses(report)["time"], "WARN")

    def test_lagging_action_warns(self):
        report = audit.audit([episode(lag=4)], FPS)
        check = report["episodes"][0]["checks"]["action"]
        self.assertEqual(check["status"], "WARN")
        self.assertEqual(check["joints"]["base.pos"]["lag_frames"], 4)

    def test_frozen_state_warns_on_error(self):
        ep = episode()
        ep["state"] = [[0.0] * 6 for _ in range(FRAMES)]       # the arm never followed
        self.assertEqual(statuses(audit.audit([ep], FPS))["action"], "WARN")

    def test_still_joints_and_gripper_are_not_judged_for_lag(self):
        joints = audit.audit([episode(gripper_at=20)], FPS)["episodes"][0]["checks"]["action"]["joints"]
        self.assertEqual(list(joints), ["base.pos"])

    def test_without_a_log_time_and_stall_are_na_and_name_the_gripper_frames(self):
        report = audit.audit([episode(gripper_at=20)], FPS)
        self.assertEqual(statuses(report)["time"], "n/a")
        stall = report["episodes"][0]["checks"]["stall"]
        self.assertEqual((stall["status"], stall["gripper_frames"]), ("n/a", [20]))
        self.assertEqual(statuses(report)["clamp"], "n/a")
        self.assertEqual(report["verdict"], "PASS")

    def test_long_loop_step_warns_as_a_stall(self):
        report = audit.audit([episode(gripper_at=20)], FPS, audit.parse_cadence(cadence_line(worst_ms=620.1)))
        self.assertEqual(statuses(report)["stall"], "WARN")

    def test_clamped_share_over_the_limit_warns(self):
        few = [1 if t < 3 else 0 for t in range(FRAMES)]
        many = [1 if t < 10 else 0 for t in range(FRAMES)]
        self.assertEqual(statuses(audit.audit([episode(clamped=few)], FPS))["clamp"], "PASS")
        self.assertEqual(statuses(audit.audit([episode(clamped=many)], FPS))["clamp"], "WARN")

    def test_logged_clamp_count_is_judged_when_the_dataset_has_no_clamp_column(self):
        # The record wrapper's line; a re-recorded episode logs twice and the last line counts.
        text = ("INFO ... record.py:32 scorbot: episode 0: 2 clamped frames\n"
                "INFO ... record.py:32 scorbot: episode 0: 27 clamped frames\n"
                "INFO ... record.py:32 scorbot: episode 1: 3 clamped frames\n")
        clamps = audit.parse_clamps(text)
        self.assertEqual(clamps, {0: 27, 1: 3})
        report = audit.audit([episode(index=0), episode(index=1), episode(index=2)], FPS, clamps=clamps)
        self.assertEqual([statuses(report, i)["clamp"] for i in range(3)], ["WARN", "PASS", "n/a"])
        self.assertIn(f"27/{FRAMES} frames clamped", report["episodes"][0]["checks"]["clamp"]["detail"])

    def test_main_reads_the_clamp_count_from_the_record_log(self):
        log = self.enterContext(mock.patch.object(audit.Path, "read_text", return_value=(
            cadence_line() + "INFO scorbot: episode 0: 20 clamped frames\n")))
        with mock.patch.object(audit, "load_episodes", return_value=([episode()], FPS)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = audit.main(["some/root", "--record-log", "record.log"])
        self.assertEqual(code, 1)
        self.assertIn("clamp  WARN", out.getvalue())
        log.assert_called_once()

    def test_cadence_lines_are_keyed_by_episode_and_discarded_ones_ignored(self):
        text = (cadence_line(0, measured_s=5.5) + "Cadence (discarded episode): 9 Hz vs 10 Hz target · "
                "12 ticks, 1.2 s measured\n" + cadence_line(1, measured_s=5.9, worst_ms=627.8))
        parsed = audit.parse_cadence(text)
        self.assertEqual(sorted(parsed), [0, 1])
        self.assertEqual(parsed[1], {"ticks": FRAMES, "measured_s": 5.9, "worst_ms": 627.8})

    def test_main_prints_the_table_and_exits_1_on_warn(self):
        with mock.patch.object(audit, "load_episodes", return_value=([episode(lag=4)], FPS)), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = audit.main(["some/root"])
        self.assertEqual(code, 1)
        self.assertIn("action WARN", out.getvalue())

    def test_main_exits_2_when_the_dataset_cannot_be_read(self):
        with mock.patch.object(audit, "load_episodes", side_effect=FileNotFoundError("no meta/info.json")), \
                contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(audit.main(["missing"]), 2)
        self.assertIn("no meta/info.json", err.getvalue())


if __name__ == "__main__":
    unittest.main()
