# Bioreactor Digital Twin Case Study

This case study uses a controlled moving-bed biofilm reactor (MBBR) to teach digital twin engineering. The executable plant simulates ammonia oxidation, the oxygen balance, and the evolution of attached biofilm. The controller receives two sensor readings, effluent ammonia and dissolved oxygen (DO). Students can change the aeration command and set experimental feed conditions.

The plant executable is the virtual reference system. The model description is public and the supplied controller is editable.

- [Model dynamics and assumptions](docs/plant-dynamics.md)
- [Plant API and data conventions](docs/interface.md)
- [Instructor setup and distribution](docs/instructor.md)
- [Getting-started notebook](BioreactorDTCaseStudy.ipynb)

## Inside the reactor

![Cutaway of a moving-bed biofilm reactor. Wastewater enters at the left and leaves through a screen at the right. A blower feeds bubbles through a floor diffuser. A magnified carrier shows biofilm on its inner surfaces.](docs/figures/mbbr-cutaway.png)

The blower supplies air to the diffuser. As bubbles rise, some oxygen dissolves in the water. Microorganisms on the moving carriers use that oxygen to oxidize ammonia. The outlet screen lets treated water leave and keeps the carriers in the tank.

## How feedback changes aeration

```mermaid
flowchart LR
    A["Ammonia target<br/>0.20 mg N/L"] --> O["Outer PI<br/>Ammonia loop"]
    O -->|"DO target"| I["Inner PI<br/>Oxygen loop"]
    I -->|"Blower command"| P["Simulated reactor"]
    F["Influent flow and ammonia"] --> P
    P -->|"Effluent ammonia"| O
    P -->|"Dissolved oxygen"| I
```

In this cascade, the outer loop uses the ammonia measurement to request more or less dissolved oxygen. The inner loop uses the measured DO to set the blower command. The plant API exposes both measurements and simulation time. Biofilm thickness and active biomass are internal states that influence how the reactor responds over longer periods.

## What overload looks like

![Three simulated traces compare effluent ammonia, dissolved oxygen, and blower command. During overload, the blower reaches 100 percent, oxygen stays below its target, and effluent ammonia rises sharply.](docs/figures/mbbr-blower-overload.png)

In this 80-hour simulation, the blower has enough capacity for DO to follow its target after the moderate load step. During the higher load, the blower reaches 100%, DO stays below its target, and ammonia builds up. Run the short feedback experiment in the [notebook](BioreactorDTCaseStudy.ipynb) to see how changing the influent changes the response.

## Run locally

Use CPython 3.11 from the repository root. Direct execution supports Windows x64 and Linux x64 or ARM64 with glibc, such as Debian 12. On macOS, use the Docker stack.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m examples.smoke_test
python -m examples.run_controller --plot results/combined.png
```

On Linux or macOS, activate the environment with `source .venv/bin/activate`. The local plant runs in a separate Python process using the supplied compiled module and SciPy. The combined run writes `results/combined.csv` and plots the measured signals, oxygen target, influent, and blower command. Its single clock covers startup, a moderate load step, a return to the nominal feed, blower saturation, and recovery.

## Run the digital twin stack

The Docker Compose stack runs the plant server, uses RabbitMQ for commands and telemetry, and stores time-series data in InfluxDB.

```mermaid
flowchart LR
    C[Student controller or notebook] <-->|"plant RPC"| R[RabbitMQ]
    R <-->|"commands and sensor readings"| B[Plant server]
    B <-->|"execution interface"| P[Compiled MBBR plant]
    B -->|"timestamped observations"| I[InfluxDB]
```

Install Docker with Compose. The default local ports are 5672 for AMQP, 15672 for RabbitMQ management, and 8086 for InfluxDB. Make sure these ports are available before starting the stack. Defaults work on one workstation. Copy `.env.example` to `.env` when you need to change credentials or bucket settings.

```powershell
docker compose up --build -d
docker compose ps
python -m examples.smoke_test --transport rabbitmq --verify-influx
python -m examples.run_controller --transport rabbitmq --hours 100
```

The RabbitMQ run performs a request and reply at each control update. Use a short run to check the network path and the local executable for the full 5,000-hour experiment. The [API guide](docs/interface.md) lists environment variables for custom credentials and examples of telemetry queries.

Inspect the plant logs or stop the stack with these commands.

```powershell
docker compose logs -f plant
docker compose down
```

InfluxDB data persist in the Compose volumes.

### Watch a paced run in InfluxDB

Start or rebuild the Compose stack with the commands above. Then run a short experiment with `--sim-hours-per-second RATE`, where `RATE` is the number of simulated hours per wall-clock second.

```powershell
python -m examples.run_controller --transport rabbitmq --hours 6 --sim-hours-per-second 0.1 --output results/paced.csv
```

In this example, six simulated hours take about one minute, with one control update per wall-clock second. The controller still advances the plant by 0.1 simulated hours per step. The runner schedules steps from the reset using a monotonic clock. Broker or plant delays can make individual updates late, and the runner still executes every step.

In InfluxDB Data Explorer at `http://localhost:8086`, select the `bioreactor` bucket and measurement, and filter by the `session` ID printed by the runner. Plot ammonia or dissolved oxygen against `_time` to watch the paced run. The server timestamps observations before batching writes, so points can appear in groups while keeping their individual wall-clock times. Use the `time_h` field or the CSV to compare experiments in simulated hours. See the [telemetry query example](docs/interface.md#rabbitmq-and-influxdb).

Omit `--sim-hours-per-second` to run as fast as the transport and plant allow. Pacing also works with `--transport local`. Use RabbitMQ when you want the stack to record the run in InfluxDB.
