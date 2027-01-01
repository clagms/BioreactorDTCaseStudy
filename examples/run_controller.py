"""Run the combined operating scenario and record the feedback signals."""

import argparse
import csv
from math import isfinite
from pathlib import Path
from time import monotonic

from bioreactor.client import PlantProcess, RabbitPlant
from bioreactor.controller import Cascade


CONTROL_STEP_H = 0.1
PHASES = (
    (0.0, 30.0, "Startup"),
    (1500.0, 40.0, "Moderate load step"),
    (2250.0, 30.0, "Nominal feed"),
    (3500.0, 120.0, "Overload"),
    (3600.0, 30.0, "Recovery"),
)


def _wall_step_s(sim_hours_per_second, hours):
    if sim_hours_per_second is None:
        return None
    if (sim_hours_per_second <= 0 or not isfinite(sim_hours_per_second)
            or not isfinite(hours / sim_hours_per_second)):
        raise ValueError("--sim-hours-per-second must be finite and positive, with a finite run duration")
    return CONTROL_STEP_H / sim_hours_per_second


def run_experiment(plant, hours=5000.0, *, sim_hours_per_second=None):
    """Run the scenario, optionally pacing steps against a monotonic wall clock."""
    dt_h = CONTROL_STEP_H
    wall_step_s = _wall_step_s(sim_hours_per_second, hours)
    controller = Cascade()
    measured = plant.reset("startup")
    started_s = monotonic()
    phase = 0
    samples = []
    for k in range(round(hours / dt_h)):
        t = k * dt_h
        if phase + 1 < len(PHASES) and t >= PHASES[phase + 1][0]:
            phase += 1
        _, influent, label = PHASES[phase]
        oxygen_target, air = controller.update(measured, dt_h)
        if wall_step_s is not None:
            deadline_s = started_s + (k + 1) * wall_step_s
            while (remaining_s := deadline_s - monotonic()) > 0:
                plant.wait(min(remaining_s, 60.0))
        next_reading = plant.step(air, 100.0, influent, dt_h)
        samples.append({
            "interval_start_h": measured.time_h,
            "time_h": next_reading.time_h,
            "phase": label,
            "influent_mg_n_l": influent,
            "flow_l_h": 100.0,
            "aeration": air,
            "ammonia_mg_n_l": next_reading.ammonia_mg_n_l,
            "ammonia_target_mg_n_l": controller.ammonia_target,
            "do_mg_o2_l": next_reading.do_mg_o2_l,
            "do_target_mg_o2_l": oxygen_target,
        })
        measured = next_reading
    return samples


def plot_experiment(samples, filename=None):
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(4, 1, sharex=True, figsize=(11, 8), layout="constrained")
    times = [sample["time_h"] for sample in samples]
    edges = [samples[0]["interval_start_h"], *times]

    def values(key):
        return [sample[key] for sample in samples]

    axes[0].stairs(values("influent_mg_n_l"), edges, baseline=None)
    axes[0].set_ylabel("Influent [mg N/L]")
    axes[1].plot(times, values("ammonia_mg_n_l"), color="#17638c")
    axes[1].plot(times, values("ammonia_target_mg_n_l"), "--", color="#b54708")
    axes[1].set_yscale("log")
    axes[1].set_ylabel("Effluent [mg N/L]")
    axes[2].plot(times, values("do_mg_o2_l"), color="#17638c", label="Measured DO")
    axes[2].stairs(values("do_target_mg_o2_l"), edges, baseline=None, linestyle="--",
                   color="#b54708", zorder=3, label="DO target")
    axes[2].set_ylabel("DO [mg O₂/L]")
    axes[2].legend()
    axes[3].stairs(values("aeration"), edges, baseline=None)
    axes[3].set_ylabel("Blower command")
    axes[3].set_ylim(-0.02, 1.05)
    axes[3].set_xlabel("Simulation time [h]")

    for axis in axes:
        for start, _, _ in PHASES[1:]:
            if start < times[-1]:
                axis.axvline(start, color="0.5", alpha=0.6)
        axis.grid(True, alpha=0.4)
    axes[-1].set_xlim(edges[0], edges[-1])
    if filename is not None:
        fig.savefig(filename, dpi=150)
    return fig


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=("local", "rabbitmq"), default="local")
    parser.add_argument("--hours", type=float, default=5000.0)
    parser.add_argument(
        "--sim-hours-per-second", type=float, metavar="RATE",
        help="pace the simulation at RATE simulated hours per wall-clock second",
    )
    parser.add_argument("--output", type=Path, default=Path("results/combined.csv"))
    parser.add_argument("--plot", type=Path)
    args = parser.parse_args()
    if not 0.1 <= args.hours <= 5000.0:
        parser.error("--hours must be between 0.1 and 5000")
    try:
        _wall_step_s(args.sim_hours_per_second, args.hours)
    except ValueError as exc:
        parser.error(str(exc))

    transport = PlantProcess if args.transport == "local" else RabbitPlant
    with transport() as plant:
        if args.transport == "rabbitmq":
            print(f"Plant session: {plant.session_id}", flush=True)
        samples = run_experiment(plant, args.hours, sim_hours_per_second=args.sim_hours_per_second)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=samples[0])
        writer.writeheader()
        writer.writerows(samples)
    if args.plot:
        args.plot.parent.mkdir(parents=True, exist_ok=True)
        plot_experiment(samples, args.plot)
    print(f"Wrote {len(samples)} samples to {args.output}.")


if __name__ == "__main__":
    main()
