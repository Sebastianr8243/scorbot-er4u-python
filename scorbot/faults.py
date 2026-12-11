"""Turn an SDK or session error into what it probably means and what to do.

Rules are checked in order: first a leading numeric code (``<code>: ...``,
also after a ``Controller is faulted: `` or ``Controller feedback is
unavailable: `` prefix), then text patterns, so a latched session or feedback
wrapper still reports its root cause when that cause is known.
"""

from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Guidance:
    key: str
    severity: str
    title: str
    meaning: str
    steps: tuple[str, ...]


REFUSED_STEPS = (
    "Nothing moved; check the cause above.",
    "Fix the input or state and try again.",
)

STOPPED_STEPS = (
    "If anything is still moving, use the physical stop, then check the arm and path.",
    "When ready, run again; each run homes first.",
)

FAULT_STEPS = (
    "If anything is still moving, use the physical stop, and do not retry in this session.",
    "Check the MOTORS LED (motors are probably off) and keep clear below the arm: whether "
    "it holds its pose with motors off is unverified.",
    "Connecting turns the motors on at the current pose, so before a new session put the "
    "arm at the start pose per the lab procedure, then home again.",
)

STEPS = {
    "refused": REFUSED_STEPS,
    "stopped": STOPPED_STEPS,
    "fault": FAULT_STEPS,
}

_PREFIXES = (
    "controller is faulted: ",
    "controller feedback is unavailable: ",
)
_LEADING_CODE_RE = re.compile(r"^(\d+): (.*)$", re.DOTALL)

_CODE_RULES = {
    14: ("home_stopped", "stopped", "Home stopped",
         "Home was stopped from outside (pendant Abort, a stop request, or session cancel). The motors were switched off."),
    201: ("impact", "fault", "Impact on a joint",
          "The controller flagged an impact: probably a collision or a stall on the named joint. On "
          "2026-12-10 and 2026-12-11 the cause was the controller replaying old messages after a CLEAR or zero."),
    300: ("emergency", "fault", "Emergency stop active",
          "The controller's emergency input bit turned on (probably the emergency stop was pressed); "
          "the session latched and queued motors off."),
    561: ("home_timeout", "fault", "Home timed out",
          "Time of homing elapsed: an axis or the whole home took too long, or the controller did "
          "not echo a CLEAR in time."),
    575: ("bad_reply", "fault", "Unreadable controller reply",
          "A USB reply packet could not be decoded or had an invalid echo lag, so the controller's "
          "state could not be read reliably."),
    577: ("usb_error", "fault", "USB communication failed",
          "A USB write or read failed during motion, so the controller link was lost and "
          "motors-off is unconfirmed."),
    911: ("motion_in_progress", "refused", "Motion already in progress",
          "Another joint move is already running, so this command was refused without stopping the "
          "active move."),
}

_RULES = (
    ("home_timeout", r"\b561:\s|\berror 561\b|did not echo the clear|homing time elapsed",
     "fault", "Home timed out",
     "Time of homing elapsed: an axis or the whole home took too long, or the controller did "
     "not echo a CLEAR in time."),
    ("stale_echo", r"messages behind",
     "fault", "Controller echo too far behind",
     "The controller is more than 50 messages behind, so replies cannot be matched to setpoints."),
    ("not_following", r"the arm is not following",
     "fault", "Arm is not following",
     "The commanded setpoint moved too far ahead of the encoder readings (past the lead limit); "
     "the arm probably stalled or was blocked."),
    ("vendor_limit", r"(?:\b572:\s|\berror 572\b).*vendor limit|commanded position is past a vendor limit",
     "fault", "Vendor limit reached during move",
     "A commanded setpoint crossed a vendor encoder or joint limit from USBC.dll / ROB_4u.INI "
     "(not measured on this arm)."),
    ("no_final_reply", r"no reply answered the move's last setpoint",
     "fault", "Final setpoint not echoed",
     "No readable reply answered the move's last setpoint before the drain wait ended."),
    ("vendor_travel", r"\b572:\s|\berror 572\b",
     "fault", "Vendor move or travel fault",
     "A vendor joint move stopped on a travel check (reply lag, following error, vendor limit, "
     "or unconfirmed end), or homing travelled too far."),
    ("home_stopped", r"\berror 14\b|pendant abort pressed|the session was cancelled",
     "stopped", "Home stopped",
     "Home was stopped from outside (pendant Abort, a stop request, or session cancel). The motors were switched off."),
    ("emergency", r"\b300:\s|\berror 300\b|emergency input active|reports an emergency stop",
     "fault", "Emergency stop active",
     "The controller's emergency input bit turned on (probably the emergency stop was pressed); "
     "the session latched and queued motors off."),
    ("impact", r"\b201:\s|error 201|impact flag|impactdetect|collision flag",
     "fault", "Impact on a joint",
     "The controller flagged an impact: probably a collision or a stall on the named joint. On "
     "2026-12-10 and 2026-12-11 the cause was the controller replaying old messages after a CLEAR or zero."),
    ("bad_reply", r"\b575:\s|\berror 575\b|unreadable reply|no readable reply",
     "fault", "Unreadable controller reply",
     "A USB reply packet could not be decoded or had an invalid echo lag, so the controller's "
     "state could not be read reliably."),
    ("usb_error", r"\b577:\s|\berror 577\b|usb error",
     "fault", "USB communication failed",
     "A USB write or read failed during motion, so the controller link was lost and "
     "motors-off is unconfirmed."),
    ("motion_in_progress", r"a joint move is in progress|another motion is running|usbc\.dll error 911",
     "refused", "Motion already in progress",
     "Another joint move is already running, so this command was refused without stopping the "
     "active move."),
    ("stream_active", r"a stream is (?:already )?active",
     "refused", "Stream already active",
     "A target stream is open, so this command was refused; close or stop the stream first."),
    ("motors_not_enabled", r"enable motors before",
     "refused", "Motors are not enabled",
     "Control and motor power have not been enabled yet in this session, so the command was "
     "refused."),
    ("vendor_limit_refused",
     r"is at the edge of its vendor limit|would pass a vendor limit|exceeds vendor limit|"
     r"would put the arm past a vendor limit|outside the travel cap or vendor limit",
     "refused", "At vendor limit",
     "The requested target or direction would cross a vendor encoder or joint limit from "
     "USBC.dll / ROB_4u.INI (not measured on this arm), so nothing moved."),
    ("invalid_joint", r"velocity jog joint must be one of",
     "refused", "Unsupported jog joint",
     "Velocity jogs only support base, shoulder, and elbow (wrist jogs are disabled)."),
    ("stopped", r"keyboardinterrupt|a stop was requested|ended early on a stop request",
     "stopped", "Stopped",
     "A stop was requested or Ctrl+C interrupted the run."),
    ("timeout", r"timed out",
     "fault", "Command timed out",
     "The controller did not answer in time. The motion state is unknown; the arm may "
     "still be moving."),
    ("error_too_large", r"error code 1\b",
     "fault", "Joint error too large",
     "Probably a stall, a collision or an impact, or the controller cut motor power "
     "(e-stop, over-current or communication time-out)."),
    ("not_settled", r"error code 2\b",
     "fault", "Joint did not settle",
     "The joint probably did not reach its target within the legacy settle loop; it "
     "may be blocked or overloaded."),
    ("feedback", r"feedback is unavailable|no fresh|stale",
     "fault", "Controller feedback lost",
     "No fresh state arrived from the controller, so the arm's position is unknown."),
    ("worker_crash", r"worker stopped|worker is not running|worker crashed",
     "fault", "USB link lost",
     "A USB worker thread stopped. The controller probably times out and cuts motor "
     "power; when is unverified."),
    ("led_gate", r"led check",
     "fault", "LED check failed",
     "The LEDs did not show the expected state. The motors are probably off or the "
     "controller is not communicating."),
    ("counts_drift", r"counts drift",
     "fault", "Counts moved with nothing commanded",
     "Something probably moved the arm or the readings (electrical noise, a push, or "
     "sagging with motors off), so the logged travel no longer describes the pose."),
    ("faulted", r"controller is faulted",
     "fault", "Session already faulted",
     "An earlier fault latched the session; nothing will move again in this session."),
)
_UNKNOWN = ("unknown", "fault", "Unexpected error", "The cause is not recognised.")


def _strip_prefixes(text: str) -> str:
    while True:
        for prefix in _PREFIXES:
            if text.startswith(prefix):
                text = text[len(prefix):]
                break
        else:
            return text


def _match_572(rest: str) -> Guidance:
    if "messages behind" in rest:
        return Guidance("stale_echo", "fault", "Controller echo too far behind",
                        "The controller is more than 50 messages behind, so replies cannot be "
                        "matched to setpoints.", STEPS["fault"])
    if "not following" in rest:
        return Guidance("not_following", "fault", "Arm is not following",
                        "The commanded setpoint moved too far ahead of the encoder readings (past "
                        "the lead limit); the arm probably stalled or was blocked.", STEPS["fault"])
    if "vendor limit" in rest:
        return Guidance("vendor_limit", "fault", "Vendor limit reached during move",
                        "A commanded setpoint crossed a vendor encoder or joint limit from "
                        "USBC.dll / ROB_4u.INI (not measured on this arm).", STEPS["fault"])
    if "no reply" in rest:
        return Guidance("no_final_reply", "fault", "Final setpoint not echoed",
                        "No readable reply answered the move's last setpoint before the drain "
                        "wait ended.", STEPS["fault"])
    return Guidance("vendor_travel", "fault", "Vendor move or travel fault",
                    "A vendor joint move stopped on a travel check (reply lag, following error, "
                    "vendor limit, or unconfirmed end), or homing travelled too far.",
                    STEPS["fault"])


def _match(candidate: str) -> Guidance | None:
    match = _LEADING_CODE_RE.match(candidate)
    if match is not None:
        code = int(match.group(1))
        if code == 572:
            return _match_572(match.group(2))
        entry = _CODE_RULES.get(code)
        if entry is not None:
            key, severity, title, meaning = entry
            return Guidance(key, severity, title, meaning, STEPS[severity])
    for key, pattern, severity, title, meaning in _RULES:
        if re.search(pattern, candidate):
            return Guidance(key, severity, title, meaning, STEPS[severity])
    return None


def guidance_for(error: str) -> Guidance:
    text = (error or "").lower()
    if not text.strip():
        return Guidance("stopped", "stopped", "Stopped",
                        "A stop was requested or Ctrl+C interrupted the run.", STEPS["stopped"])
    stripped = _strip_prefixes(text)
    if stripped:
        matched = _match(stripped)
        if matched is not None:
            return matched
    if stripped != text:
        matched = _match(text)
        if matched is not None:
            return matched
    return Guidance(*_UNKNOWN, STEPS["fault"])


def format_guidance(guidance: Guidance) -> str:
    lines = [f"{guidance.title}: {guidance.meaning}"]
    lines += [f"  {number}. {step}" for number, step in enumerate(guidance.steps, start=1)]
    return "\n".join(lines)
