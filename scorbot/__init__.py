"""Python interface for the ScorBot ER-4U.

Experimental: this package is "Stack 2", our own USB protocol (``Scorbot``, ``SimulatedScorbot``). It has never
moved the arm. The vendor-DLL fallback (Stack 1) lives in its own repository,
https://github.com/Sebastianr8243/scorbot-er4u-stack1.
"""

from .robot import GripperMove, MotionStopped, Scorbot, ScorbotError
from .simulated import SimulatedScorbot
from .state import RobotState
from .streaming import Stream, StreamRefused

__all__ = ["GripperMove", "MotionStopped", "Scorbot", "ScorbotError", "RobotState", "SimulatedScorbot",
           "Stream", "StreamRefused"]
