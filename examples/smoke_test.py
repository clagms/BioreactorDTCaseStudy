"""Check plant inputs, sensors, and simulated time through either transport."""

import argparse
import math
import time

from bioreactor.client import PlantError, PlantProcess, RabbitPlant


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--transport", choices=("local", "rabbitmq"), default="local")
    parser.add_argument("--verify-influx", action="store_true")
    args = parser.parse_args()
    if args.verify_influx and args.transport != "rabbitmq":
        parser.error("--verify-influx requires --transport rabbitmq.")
    transport = PlantProcess if args.transport == "local" else RabbitPlant
    with transport() as plant:
        initial = plant.reset("nominal")
        observed_times_h = [initial.time_h]
        for _ in range(10):
            final = plant.step(0.35, 100, 30, 0.1)
            observed_times_h.append(final.time_h)
        assert math.isclose(final.time_h, 1.0, abs_tol=1e-8)
        assert final.do_mg_o2_l > initial.do_mg_o2_l
        try:
            plant.step(1.5, 100, 30, 0.1)
        except PlantError:
            assert plant.read() == final
        else:
            raise AssertionError("The plant accepted an invalid blower command.")
        if args.verify_influx:
            verify_influx(plant.session_id, observed_times_h)
    print(f"{args.transport} plant check passed. Last sample {final}.")


def verify_influx(session, expected_times_h):
    import os

    from influxdb_client import InfluxDBClient

    org = os.environ.get("INFLUX_ORG", "course")
    bucket = os.environ.get("INFLUX_BUCKET", "bioreactor")
    with InfluxDBClient(
        url=os.environ.get("INFLUX_URL", "http://127.0.0.1:8086"),
        token=os.environ.get("INFLUX_TOKEN", "bioreactor-local-development-token"),
        org=org,
    ) as influx:
        for _ in range(10):
            tables = influx.query_api().query(
                'from(bucket: _bucket) |> range(start: -10m) '
                '|> filter(fn: (r) => r._measurement == "bioreactor" '
                'and r.session == _session and r._field == "time_h")',
                params={"_bucket": bucket, "_session": session},
            )
            samples = sorted(
                (record.get_time(), record.get_value()) for table in tables for record in table.records
            )
            if len(samples) == len(expected_times_h) and all(
                math.isclose(value, expected, abs_tol=1e-8)
                for (_, value), expected in zip(samples, expected_times_h)
            ):
                print(f"InfluxDB recorded all {len(samples)} samples in order.")
                return
            time.sleep(1)
    raise AssertionError("InfluxDB did not record the complete sample sequence.")


if __name__ == "__main__":
    main()
