"""Let one open Dhwani page control another, such as a phone controlling the laptop.

Each page keeps one event stream open and tells us what it is playing. Nothing is stored: a page that
closes is gone from the list. main.py limits all of this to the home network.
"""
from __future__ import annotations

import asyncio
import json
import time
from typing import Any, AsyncIterator, Literal, Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

PING_SECONDS = 15
STALE_SECONDS = 150  # pages report at least once a minute, even in the background
MAX_DEVICES = 30

router = APIRouter(prefix="/api/devices")


class State(BaseModel):
    name: str = Field(min_length=1, max_length=32)
    track_id: Optional[int] = None
    playing: bool = False
    position: float = Field(0, ge=0, le=1e6, allow_inf_nan=False)
    volume: Optional[float] = Field(None, ge=0, le=1)  # None: this device can't change it
    blocked: bool = False  # the browser refuses to play until the page is touched


class Command(BaseModel):
    sender: str = Field(max_length=64)
    action: Literal["play_queue", "play", "pause", "next", "previous", "seek", "volume", "hand_over"]
    track_ids: list[int] = Field(default=[], max_length=20000)
    index: int = Field(0, ge=0)
    label: str = Field("Queue", max_length=120)
    position: float = Field(0, ge=0, le=1e6, allow_inf_nan=False)
    playing: bool = True
    volume: float = Field(1, ge=0, le=1)


class Device:
    def __init__(self, name: str) -> None:
        self.state = State(name=name)
        self.events: asyncio.Queue[dict[str, Any] | None] = asyncio.Queue(maxsize=200)
        self.seen = time.monotonic()

    def send(self, event: dict[str, Any]) -> None:
        try:
            self.events.put_nowait(event)
        except asyncio.QueueFull:
            pass  # not reading any more: it is dropped once stale


# Only touched from the server's event loop
devices: dict[str, Device] = {}


def announce() -> None:
    """Tell every page which devices there are and what they play."""
    now = time.monotonic()
    for device_id in [i for i, d in devices.items() if now - d.seen > STALE_SECONDS]:
        del devices[device_id]  # its stream then ends by itself, and a living page reconnects
    listing = [{"id": i, **d.state.model_dump()} for i, d in devices.items()]
    for d in devices.values():
        d.send({"type": "devices", "devices": listing})


async def listen(device_id: str, name: str) -> AsyncIterator[str]:
    device = Device(name)
    before = devices.get(device_id)
    if before:  # the same page reconnecting
        device.state = before.state
    devices[device_id] = device
    announce()
    try:
        while devices.get(device_id) is device:
            try:
                event = await asyncio.wait_for(device.events.get(), PING_SECONDS)
            except asyncio.TimeoutError:
                yield ": still here\n\n"
                continue
            yield f"data: {json.dumps(event)}\n\n"
    finally:
        if devices.get(device_id) is device:
            del devices[device_id]
            announce()


@router.get("/events")
async def events(id: str = Query(min_length=8, max_length=64), name: str = Query(min_length=1, max_length=32)):
    if id not in devices and len(devices) >= MAX_DEVICES:
        raise HTTPException(429, "Too many devices are connected")
    return StreamingResponse(
        listen(id, name), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )


@router.post("/{device_id}/state")
async def update_state(device_id: str, state: State) -> dict:
    device = devices.get(device_id)
    if not device:
        raise HTTPException(404, "This device is not connected")
    device.seen = time.monotonic()
    device.state = state
    announce()
    return {"ok": True}


@router.post("/{device_id}/command")
async def send_command(device_id: str, command: Command) -> dict:
    device = devices.get(device_id)
    if not device:
        raise HTTPException(404, "That device is no longer connected")
    if command.sender not in devices:
        raise HTTPException(403, "Only a connected device can control another")
    device.send({"type": "command", "command": command.model_dump()})
    return {"ok": True}
