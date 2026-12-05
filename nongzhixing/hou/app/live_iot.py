"""Short-lived, owner-scoped telemetry for the public sensor dashboard."""

import asyncio
import json
import time

from pydantic import BaseModel, Field, model_validator
from redis.exceptions import RedisError


WINDOW_MS = 300_000
STALE_MS = 12_000


class LiveSample(BaseModel):
    temperature: float | None = Field(default=None, ge=-50, le=70)
    humidity: float | None = Field(default=None, ge=0, le=100)
    soil: float | None = Field(default=None, ge=0, le=100)
    soil_voltage: float | None = Field(default=None, ge=0, le=3.6)
    soil_raw: int | None = Field(default=None, ge=0, le=65535)

    @model_validator(mode="after")
    def require_reading(self):
        if all(value is None for value in (self.temperature, self.humidity, self.soil, self.soil_voltage)):
            raise ValueError("至少需要一项实测读数")
        return self


def stream_key(device_id):
    return f"nx:iot:live:{device_id}"


async def publish(cache, device_id, body):
    if not await cache.set(f"nx:iot:live-rate:{device_id}", "1", nx=True, px=140):
        return False
    key = stream_key(device_id)
    sample = {"time": time.time_ns() // 1_000_000, **body.model_dump()}
    async with cache.pipeline(transaction=True) as pipeline:
        pipeline.xadd(key, {"reading": json.dumps(sample)}, maxlen=1800)
        pipeline.expire(key, 360)
        await pipeline.execute()
    return True


def event(state, samples=(), *, device="", plot=""):
    body = {"state": state, "samples": list(samples), "port": device, "plot": plot}
    return "data: " + json.dumps(body, ensure_ascii=False, separators=(",", ":")) + "\n\n"


async def newest_device(cache, devices):
    async with cache.pipeline(transaction=False) as pipeline:
        for device_id, _, _ in devices:
            pipeline.xrevrange(stream_key(device_id), count=1)
        streams = await pipeline.execute()

    available = [(device, entries[0][0]) for device, entries in zip(devices, streams) if entries]
    if available:
        return max(available, key=lambda item: tuple(map(int, item[1].split("-"))))[0]
    return None


async def cloud_sensor_events(cache, devices):
    """Keep all samples in an SSE connection scoped to one registered device."""
    try:
        selected = await newest_device(cache, devices)
        if selected is None:
            yield event("waiting")
        while selected is None:
            await asyncio.sleep(1)
            selected = await newest_device(cache, devices)
            if selected is None:
                yield ": keepalive\n\n"

        device_id, device, plot = selected
        key = stream_key(device_id)
        cutoff = time.time_ns() // 1_000_000 - WINDOW_MS
        entries = await cache.xrange(key, min=f"{cutoff}-0")
        samples = [json.loads(fields["reading"]) for _, fields in entries]
        cursor = entries[-1][0] if entries else "0-0"
        last_seen = samples[-1]["time"] if samples else 0
        status = "live" if time.time_ns() // 1_000_000 - last_seen < STALE_MS else "stale"
        yield event(status, samples, device=device, plot=plot)

        while True:
            changes = await cache.xread({key: cursor}, count=100, block=1000)
            if changes:
                entries = changes[0][1]
                cursor = entries[-1][0]
                status = "live"
                last_seen = json.loads(entries[-1][1]["reading"])["time"]
                yield event(status, (json.loads(fields["reading"]) for _, fields in entries), device=device, plot=plot)
            elif status == "live" and time.time_ns() // 1_000_000 - last_seen >= STALE_MS:
                status = "stale"
                yield event(status, device=device, plot=plot)
            else:
                yield ": keepalive\n\n"
    except RedisError:
        yield event("unavailable")
