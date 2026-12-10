"""record_raw_state operator LED prompts and interrupt handling."""

import contextlib
import io
import unittest

from examples import record_raw_state


class BenchGateTests(unittest.TestCase):
    def test_termination_signals_raise_keyboard_interrupt_then_restore(self):
        import signal
        before = signal.getsignal(signal.SIGTERM)
        with record_raw_state.termination_as_interrupt():
            handler = signal.getsignal(signal.SIGTERM)
            with self.assertRaises(KeyboardInterrupt):
                handler(signal.SIGTERM, None)
            if hasattr(signal, "SIGBREAK"):
                self.assertIs(signal.getsignal(signal.SIGBREAK), handler)
        self.assertIs(signal.getsignal(signal.SIGTERM), before)


class LedPromptTests(unittest.TestCase):
    def observe(self, answers, **expect):
        rows = []
        remaining = iter(answers)

        def ask(_prompt):
            try:
                return next(remaining)
            except StopIteration:
                raise EOFError from None

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            record_raw_state.observe_leds("after_disable", lambda kind, **f: rows.append(
                dict(type=kind, **f)), ask=ask, **expect)
        return rows, stdout.getvalue()

    def test_keys_are_case_insensitive_and_words_work(self):
        rows, out = self.observe(["N", "green"], expect_motors="off", expect_power="green")
        self.assertEqual(rows, [dict(type="led_observation", step="after_disable",
                                     motors_led="off", power_led="green",
                                     expected_motors_led="off", expected_power_led="green")])
        self.assertNotIn("WARNING", out)

    def test_invalid_input_is_asked_again_then_recorded_unsure(self):
        rows, out = self.observe(["maybe", "Y", "x", "x", "x"], expect_motors="off")
        self.assertEqual(rows[0]["motors_led"], "lit")
        self.assertEqual(rows[0]["power_led"], "unsure")
        self.assertEqual(rows[0]["defaulted_to_unsure"], ["power_led"])
        self.assertIn("Type one key: y/n/u", out)
        self.assertEqual(rows[1]["type"], "led_mismatch")  # lit while expected off

    def test_end_of_input_records_unsure_without_blocking(self):
        def closed(_prompt):
            raise EOFError
        rows, _ = self.observe([], expect_motors="off")  # input ends at once
        self.assertEqual(rows[0]["motors_led"], "unsure")
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(record_raw_state.ask_key("?", record_raw_state.POWER_KEYS, closed),
                             ("unsure", False))

    def test_unsure_is_never_a_mismatch(self):
        rows, _ = self.observe(["u", "u"], expect_motors="off", expect_power="green")
        self.assertEqual([r["type"] for r in rows], ["led_observation"])

    def test_power_orange_while_connected_is_a_mismatch(self):
        rows, out = self.observe(["n", "o"], expect_motors="off", expect_power="green")
        self.assertEqual(rows[1]["led"], "power")
        self.assertIn("ORANGE", out)
        self.assertEqual(rows[1]["type"], "led_mismatch")


if __name__ == "__main__":
    unittest.main()
