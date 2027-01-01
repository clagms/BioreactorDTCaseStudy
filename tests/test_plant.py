import unittest

from bioreactor.client import Observation, PlantError, PlantProcess
from bioreactor.controller import Cascade


class PlantTests(unittest.TestCase):
    def test_reset_and_read_are_deterministic(self):
        with PlantProcess() as plant:
            startup = plant.reset("startup")
            self.assertEqual(startup, Observation(0.0, 3.0, 1.0))
            next_reading = plant.step(0.4, 100, 30)
            self.assertAlmostEqual(next_reading.time_h, 0.1)
            self.assertEqual(next_reading, plant.read())
            self.assertEqual(startup, plant.reset("startup"))
            self.assertEqual(next_reading, plant.step(0.4, 100, 30))

    def test_rejected_step_does_not_change_the_plant(self):
        with PlantProcess() as plant:
            initial = plant.reset("nominal")
            for args in ((1.1, 100, 30, 0.1), (0.3, 100, 30, float("nan"))):
                with self.subTest(args=args), self.assertRaises(PlantError):
                    plant.step(*args)
            self.assertEqual(plant.read(), initial)

    def test_two_instances_are_independent(self):
        with PlantProcess() as a, PlantProcess() as b:
            initial = a.reset()
            self.assertEqual(b.reset(), initial)
            a.step(0.6, 100, 40)
            self.assertEqual(b.read(), initial)

    def test_overload_drives_the_blower_to_its_limit(self):
        with PlantProcess() as plant:
            reading = plant.reset()
            controller = Cascade()
            for _ in range(50):
                target, air = controller.update(reading, 0.1)
                reading = plant.step(air, 100, 120)
            self.assertEqual(air, 1.0)
            self.assertEqual(target, 3.0)
            self.assertGreater(reading.ammonia_mg_n_l, 1.0)
            self.assertLess(reading.do_mg_o2_l, target)


if __name__ == "__main__":
    unittest.main()
