"""``lerobot-record`` plus one log line per recorded episode with the clamp count and calibration source hash.

    python -m lerobot_robot_scorbot.record <the same arguments as lerobot-record>

``ScorbotRobot.send_action`` writes what it sent into the action dict it was given, and lerobot-record
(0.7.0) records that dict after the call, so the dataset's action is what the arm was sent. That holds
only while LeRobot's default pipelines pass the dict through unchanged; this refuses to start otherwise.
LeRobot's installed files are not changed; ``record_loop`` is wrapped in this process only.
"""

import logging


def _check_same_dict():
    from lerobot.processor import make_default_processors
    teleop, robot, _ = make_default_processors()
    action, obs = {"base.pos": 0.0}, {}
    if robot((teleop((action, obs)), obs)) is not action:
        raise RuntimeError("This lerobot copies the action between teleoperator and robot, so the dataset "
                           "would record the asked action, not the sent one. Check lerobot_record.record_loop.")


def main():
    from lerobot.scripts import lerobot_record
    _check_same_dict()
    loop = lerobot_record.record_loop

    def record_loop(*, robot, dataset=None, **kw):
        before = robot.clamped_frames
        loop(robot=robot, dataset=dataset, **kw)
        if dataset is not None:     # the reset phase records nothing
            # total_episodes is the index LeRobot gives the episode being recorded; scripts/dataset_audit.py
            # reads this line (a re-recorded episode logs again and the last line counts).
            logging.info("scorbot: episode %d: %d clamped frames, calibration_source_sha256=%s",
                         dataset.meta.total_episodes, robot.clamped_frames - before, robot.calibration_source_sha256)

    lerobot_record.record_loop = record_loop
    lerobot_record.main()


if __name__ == "__main__":
    main()
