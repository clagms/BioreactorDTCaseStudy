"""Editable ammonia-to-DO cascade used as the course baseline."""

from dataclasses import dataclass


@dataclass
class PI:
    kp: float
    ki: float
    minimum: float
    maximum: float
    integral_output: float

    def update(self, error, dt_h, *, lower_blocked=False, upper_blocked=False):
        if (upper_blocked and error > 0) or (lower_blocked and error < 0):
            dt_h = 0.0
        candidate = self.integral_output + self.ki * error * dt_h
        requested = self.kp * error + candidate
        if not ((requested > self.maximum and error > 0)
                or (requested < self.minimum and error < 0)):
            self.integral_output = candidate
        return min(self.maximum, max(self.minimum, requested))


class Cascade:
    """Recommend a DO target and bounded aeration from the two sensor readings."""

    def __init__(self, ammonia_target=0.20):
        self.ammonia_target = ammonia_target
        self.ammonia_loop = PI(2.0, 0.08, 0.5, 3.0, integral_output=0.83)
        self.oxygen_loop = PI(0.25, 0.8, 0.0, 1.0, integral_output=0.30)
        self.aeration = 0.30

    def update(self, reading, dt_h):
        oxygen_target = self.ammonia_loop.update(
            reading.ammonia_mg_n_l - self.ammonia_target,
            dt_h,
            lower_blocked=self.aeration == 0.0,
            upper_blocked=self.aeration == 1.0,
        )
        self.aeration = self.oxygen_loop.update(oxygen_target - reading.do_mg_o2_l, dt_h)
        return oxygen_target, self.aeration
