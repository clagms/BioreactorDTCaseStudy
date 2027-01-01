# Plant interface

`PlantProcess` and `RabbitPlant` expose the same Python methods. Use a context manager to release the plant when an experiment ends.

```python
from bioreactor.client import PlantProcess

with PlantProcess() as plant:
    initial = plant.reset("nominal")
    current = plant.step(aeration=0.35, flow_l_h=100,
                         influent_mg_n_l=40, dt_h=0.1)
    print(initial, current)
```

Use `RabbitPlant` in place of `PlantProcess` to send the same commands to the Docker stack or a course endpoint.

| Method | Effect |
|---|---|
| `reset("nominal")` | Starts a new experiment at the nominal operating point and resets simulation time to zero. |
| `reset("startup")` | Starts a new experiment with an underdeveloped biofilm and resets simulation time to zero. |
| `read()` | Reads the current observation without advancing time. |
| `step(aeration, flow_l_h, influent_mg_n_l, dt_h=0.1)` | Holds the inputs constant for the interval, advances the plant, and returns the end-of-interval observation. |
| `wait(duration_s)` | Waits in wall-clock time without advancing the simulation. The RabbitMQ client services the broker connection during the wait. |
| `close()` | Releases the local process or server session. |

Return values have fields `time_h`, `ammonia_mg_n_l`, and `do_mg_o2_l`. The latter two are measured concentrations in the bulk liquid. Internal biofilm states and plant coefficients are unavailable through the interface.

| Step input | Accepted range |
|---|---|
| `aeration` | 0–1, dimensionless |
| `flow_l_h` | 50–150 L/h |
| `influent_mg_n_l` | 0–150 mg N/L |
| `dt_h` | 0.001–10 simulated hours |

A rejected input leaves the plant at its current time. A network timeout can occur after a valid step has executed. Read the simulation time before repeating a command. Treat measurements as samples at the end of the held interval. The CSV logger records both interval boundaries.

## RabbitMQ and InfluxDB

- RabbitMQ exchange `bioreactor`, type `topic`. Requests use routing key `plant.rpc` and carry a reply queue and correlation ID. The supplied client manages both.
- A request body contains a random session identifier, method, and arguments. Open a session with `reset`. Sessions have independent reactor states.
- After successful resets and steps, telemetry is published to `plant.telemetry.<session>`. The same observations are written to InfluxDB measurement `bioreactor`, tagged by `session`.
- InfluxDB `_time` records when the plant server handles each observation, before writes are batched. The `time_h` field gives the corresponding simulation time. See [paced controller runs](../README.md#watch-a-paced-run-in-influxdb) to spread samples over wall-clock time.

This Flux query selects effluent-ammonia samples for one run from the local bucket. Replace `paste-session-id` with the ID printed by the controller runner.

```flux
from(bucket: "bioreactor")
  |> range(start: -1h)
  |> filter(fn: (r) => r._measurement == "bioreactor"
      and r.session == "paste-session-id"
      and r._field == "ammonia_mg_n_l")
```

Set `RABBITMQ_HOST`, `RABBITMQ_PORT`, `RABBITMQ_USER`, `RABBITMQ_PASSWORD`, and optionally `RABBITMQ_VHOST` in the environment of the Python client when using different broker settings. For the Influx smoke test, the equivalent variables are `INFLUX_URL`, `INFLUX_ORG`, `INFLUX_BUCKET`, and `INFLUX_TOKEN`. When customizing Compose with `.env`, export the matching variables to the client shell as well.
