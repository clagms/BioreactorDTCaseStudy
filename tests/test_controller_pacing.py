import unittest
from unittest.mock import Mock, patch

from bioreactor.client import Observation
from examples.run_controller import run_experiment


class ControllerPacingTests(unittest.TestCase):
    def test_deadlines_include_rpc_time_and_keep_every_step(self):
        clock_s = 0.0
        dispatched_at_s = []
        readings = iter(Observation(i / 10, 0.2, 0.8) for i in range(1, 5))
        rpc_delays_s = iter((0.2, 1.3, 0.2, 0.2))

        def wait(duration_s):
            nonlocal clock_s
            clock_s += duration_s

        def reset(_mode):
            wait(5.0)
            return Observation(0.0, 0.2, 0.8)

        def step(*_args):
            dispatched_at_s.append(clock_s)
            wait(next(rpc_delays_s))
            return next(readings)

        plant = Mock()
        plant.reset.side_effect = reset
        plant.wait.side_effect = wait
        plant.step.side_effect = step
        with patch("examples.run_controller.monotonic", side_effect=lambda: clock_s):
            samples = run_experiment(plant, hours=0.4, sim_hours_per_second=0.1)

        self.assertEqual([sample["time_h"] for sample in samples], [0.1, 0.2, 0.3, 0.4])
        self.assertEqual(dispatched_at_s, [6.0, 7.0, 8.3, 9.0])


if __name__ == "__main__":
    unittest.main()
