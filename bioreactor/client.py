"""Use the plant over a local process or the RabbitMQ request/reply interface."""

import json
import os
import platform
import subprocess
import sys
import time
import uuid
from dataclasses import dataclass
from pathlib import Path


EXCHANGE = "bioreactor"
RPC_KEY = "plant.rpc"
RPC_QUEUE = "bioreactor.plant"

RUN_PLANT = """
import sys
from importlib.util import module_from_spec, spec_from_file_location

spec = spec_from_file_location("_mbbr_plant", sys.argv[1])
plant = module_from_spec(spec)
spec.loader.exec_module(plant)
plant.run()
"""


class PlantError(RuntimeError):
    """The plant rejected a command or the transport failed."""


@dataclass(frozen=True)
class Observation:
    time_h: float
    ammonia_mg_n_l: float
    do_mg_o2_l: float


def observation(reply):
    if not reply["ok"]:
        raise PlantError(reply["error"])
    return Observation(**reply["observation"])


def plant_module_path():
    if sys.version_info[:2] != (3, 11) or platform.python_implementation() != "CPython":
        raise PlantError("Local plant execution requires CPython 3.11. Use RabbitMQ from another runtime.")
    configured = os.environ.get("BIOREACTOR_PLANT_MODULE")
    if configured:
        return Path(configured)
    system = platform.system().lower()
    machine = platform.machine().lower()
    arch = {"amd64": "amd64", "x86_64": "amd64", "aarch64": "arm64", "arm64": "arm64"}.get(machine)
    suffix = ".pyd" if system == "windows" else ".so"
    filename = f"bioreactor-{system}-{arch}{suffix}"
    path = Path(__file__).resolve().parents[1] / "plant" / "bin" / filename
    if not path.is_file():
        raise PlantError(f"No compiled plant for {system}/{machine}. Use the RabbitMQ transport.")
    return path


class PlantProcess:
    """Start one independent plant and exchange commands over standard I/O."""

    def __init__(self, path=None):
        module = Path(path).resolve() if path else plant_module_path()
        self.process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", RUN_PLANT, str(module)],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            text=True, encoding="utf-8", bufsize=1,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def _invoke(self, line):
        try:
            self.process.stdin.write(line + "\n")
            self.process.stdin.flush()
            reply = self.process.stdout.readline()
        except (OSError, ValueError) as exc:
            raise PlantError("The plant process is unavailable.") from exc
        if not reply:
            raise PlantError("The plant process exited without replying.")
        try:
            return observation(json.loads(reply))
        except (KeyError, TypeError, ValueError) as exc:
            raise PlantError("The plant process returned an invalid response.") from exc

    def reset(self, mode="nominal"):
        if mode not in ("nominal", "startup"):
            raise PlantError("Reset mode must be nominal or startup.")
        return self._invoke(f"reset {mode}")

    def read(self):
        return self._invoke("read")

    def step(self, aeration, flow_l_h, influent_mg_n_l, dt_h=0.1):
        values = (aeration, flow_l_h, influent_mg_n_l, dt_h)
        try:
            numbers = " ".join(str(float(value)) for value in values)
        except (TypeError, ValueError, OverflowError) as exc:
            raise PlantError("Step inputs must be numbers.") from exc
        return self._invoke(f"step {numbers}")

    def wait(self, duration_s):
        """Wait in wall-clock time without advancing the simulation."""
        time.sleep(duration_s)

    def close(self):
        if self.process.poll() is None:
            self.process.stdin.close()
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()


def broker_parameters():
    import pika

    credentials = pika.PlainCredentials(
        os.environ.get("RABBITMQ_USER", "bioreactor"),
        os.environ.get("RABBITMQ_PASSWORD", "bioreactor-local"),
    )
    return pika.ConnectionParameters(
        host=os.environ.get("RABBITMQ_HOST", "127.0.0.1"),
        port=int(os.environ.get("RABBITMQ_PORT", "5672")),
        virtual_host=os.environ.get("RABBITMQ_VHOST", "/"),
        credentials=credentials,
        socket_timeout=5,
        blocked_connection_timeout=10,
    )


class RabbitPlant:
    """Use one plant session through the RabbitMQ bridge."""

    def __init__(self, timeout=10.0):
        import pika

        self._pika = pika
        self._connection = pika.BlockingConnection(broker_parameters())
        self.session_id = uuid.uuid4().hex
        self._timeout = timeout
        self._ready = False
        try:
            self._channel = self._connection.channel()
            self._channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic")
            queue = self._channel.queue_declare(queue="", exclusive=True, auto_delete=True)
            self._reply_queue = queue.method.queue
            self._channel.basic_consume(self._reply_queue, self._on_reply, auto_ack=True)
        except Exception:
            if self._connection.is_open:
                self._connection.close()
            raise

    def _on_reply(self, _channel, _method, properties, body):
        if properties.correlation_id == self._correlation:
            self._reply = json.loads(body)

    def _invoke(self, method, **arguments):
        self._correlation = uuid.uuid4().hex
        self._reply = None
        request = {"session": self.session_id, "method": method, "arguments": arguments}
        self._channel.basic_publish(
            exchange=EXCHANGE,
            routing_key=RPC_KEY,
            body=json.dumps(request),
            properties=self._pika.BasicProperties(
                reply_to=self._reply_queue, correlation_id=self._correlation,
                content_type="application/json",
            ),
        )
        deadline = time.monotonic() + self._timeout
        while self._reply is None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PlantError("Plant request timed out. Read the simulation time before retrying.")
            self._connection.process_data_events(time_limit=min(remaining, 0.1))
        return self._reply

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def reset(self, mode="nominal"):
        self._ready = True
        return observation(self._invoke("reset", mode=mode))

    def read(self):
        return observation(self._invoke("read"))

    def step(self, aeration, flow_l_h, influent_mg_n_l, dt_h=0.1):
        return observation(self._invoke(
            "step", aeration=aeration, flow_l_h=flow_l_h,
            influent_mg_n_l=influent_mg_n_l, dt_h=dt_h,
        ))

    def wait(self, duration_s):
        """Wait in wall-clock time while servicing the broker connection."""
        self._connection.sleep(duration_s)

    def close(self):
        if self._connection.is_open:
            try:
                if self._ready:
                    self._invoke("close")
            except (PlantError, self._pika.exceptions.AMQPError):
                pass
            finally:
                if self._connection.is_open:
                    self._connection.close()
