"""RabbitMQ bridge and time-series logger for the executable plant."""

import json
import logging
import os
import re
from dataclasses import asdict
from time import time_ns

import pika

from bioreactor.client import EXCHANGE, RPC_KEY, RPC_QUEUE, PlantError, PlantProcess, broker_parameters


LOG = logging.getLogger(__name__)


class PlantSessions:
    def __init__(self):
        self.plants = {}

    def invoke(self, request):
        session = request.get("session")
        method = request.get("method")
        arguments = request.get("arguments", {})
        if not isinstance(session, str) or not re.fullmatch(r"[a-f0-9]{32}", session):
            raise PlantError("Invalid plant session identifier.")
        if not isinstance(arguments, dict):
            raise PlantError("Arguments must be an object.")
        if method not in ("reset", "read", "step", "close"):
            raise PlantError("Unknown plant method.")

        if method == "close":
            plant = self.plants.pop(session, None)
            if plant is not None:
                plant.close()
            return {"ok": True}

        plant = self.plants.get(session)
        if plant is None:
            if method != "reset":
                raise PlantError("Reset this plant session first.")
            if len(self.plants) >= 64:
                raise PlantError("All plant sessions are in use. Close an idle session.")
            plant = PlantProcess()
            try:
                reading = plant.reset(**arguments)
            except Exception:
                plant.close()
                raise
            self.plants[session] = plant
        else:
            call = {"reset": plant.reset, "read": plant.read, "step": plant.step}[method]
            reading = call(**arguments)
        return {"ok": True, "observation": asdict(reading)}

    def close(self):
        for plant in self.plants.values():
            plant.close()


def publish_telemetry(channel, request, reading, writer):
    observed_at_ns = time_ns()
    session = request["session"]
    fields = dict(reading)
    if request["method"] == "step":
        fields.update({key: float(value) for key, value in request["arguments"].items()})
    channel.basic_publish(
        exchange=EXCHANGE, routing_key=f"plant.telemetry.{session}",
        body=json.dumps({"session": session, **fields}),
        properties=pika.BasicProperties(content_type="application/json"),
    )
    if writer is not None:
        writer.write(
            bucket=os.environ.get("INFLUX_BUCKET", "bioreactor"),
            record={
                "measurement": "bioreactor",
                "tags": {"session": session},
                "fields": fields,
                "time": observed_at_ns,
            },
        )


def serve(writer):
    sessions = PlantSessions()
    connection = pika.BlockingConnection(broker_parameters())
    try:
        channel = connection.channel()
        channel.exchange_declare(exchange=EXCHANGE, exchange_type="topic")
        channel.queue_declare(queue=RPC_QUEUE)
        channel.queue_bind(exchange=EXCHANGE, queue=RPC_QUEUE, routing_key=RPC_KEY)
        channel.basic_qos(prefetch_count=1)

        def on_request(ch, delivery, properties, body):
            if not properties.reply_to or not properties.correlation_id:
                ch.basic_ack(delivery.delivery_tag)
                return
            try:
                request = json.loads(body)
                if not isinstance(request, dict):
                    raise PlantError("Request must be an object.")
                reply = sessions.invoke(request)
            except (TypeError, ValueError, PlantError, OSError) as exc:
                reply = {"ok": False, "error": str(exc)}
            ch.basic_publish(
                exchange="", routing_key=properties.reply_to, body=json.dumps(reply),
                properties=pika.BasicProperties(
                    correlation_id=properties.correlation_id, content_type="application/json",
                ),
            )
            ch.basic_ack(delivery.delivery_tag)
            if reply["ok"] and request["method"] in ("reset", "step"):
                try:
                    publish_telemetry(ch, request, reply["observation"], writer)
                except Exception:
                    LOG.exception("Could not write telemetry for this sample.")

        channel.basic_consume(queue=RPC_QUEUE, on_message_callback=on_request)
        LOG.info("Bioreactor plant ready on %s.", RPC_KEY)
        channel.start_consuming()
    finally:
        sessions.close()
        if connection.is_open:
            connection.close()


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    url = os.environ.get("INFLUX_URL")
    if not url:
        serve(None)
        return

    from influxdb_client import InfluxDBClient, WriteOptions

    with InfluxDBClient(
        url=url, token=os.environ["INFLUX_TOKEN"], org=os.environ.get("INFLUX_ORG", "course"),
    ) as influx:
        with influx.write_api(write_options=WriteOptions(batch_size=500, flush_interval=1000)) as writer:
            serve(writer)


if __name__ == "__main__":
    main()
