"""Regression tests: presets are the heating schedules, not the upper limit.

Background: a device can have a heating schedule (``Parameter`` =
``MinTemperature``) and an upper-limit schedule (``MaxTemperature``) active at
the same time. ``_update_schedules`` kept the *last* schedule with
``Active: true``, so the limit schedule became ``active_schedule`` and every
schedule — limits included — was offered as a preset. Home Assistant then
reported e.g. ``preset_mode: MaxTemperature`` while the Themo app showed the
heating schedule, and ``climate.set_preset_mode`` appeared to work until the
next refresh.

The payloads below mirror the live API (``GET /api/environments/{env}/devices/
{id}/schedules`` and ``.../devices/{id}?state=true``).
"""

import asyncio
from typing import Any, cast

from pythemo.models import Device

DEVICE_ID = "d1"
ENVIRONMENT_ID = "e1"


def _schedule(
    schedule_id: int,
    name: str,
    *,
    active: bool,
    parameter: str | None = "MinTemperature",
) -> dict[str, Any]:
    schedule = {
        "Id": schedule_id,
        "DeviceId": DEVICE_ID,
        "Name": name,
        "Active": active,
        "Unit": "C",
    }
    if parameter is not None:
        schedule["Parameter"] = parameter
    return schedule


class FakeClient:
    """Return canned schedule/device payloads and record writes."""

    def __init__(
        self,
        schedules: list[dict[str, Any]],
        active_schedule_id: int | None,
    ) -> None:
        self.schedules = schedules
        self.active_schedule_id = active_schedule_id
        self.updated_schedule_id: int | None = None

    async def get_device_data(
        self,
        environment_id: str,
        device_id: str,
    ) -> dict[str, Any]:
        data: dict[str, Any] = {
            "Id": device_id,
            "Name": "Eteinen",
            "DeviceId": device_id,
            "State": {"CS": True},
        }
        if self.active_schedule_id is not None:
            data["ActiveScheduleId"] = self.active_schedule_id
        return data

    async def get_device_schedules(
        self,
        environment_id: str,
        device_id: str,
    ) -> list[dict[str, Any]]:
        return self.schedules

    async def update_schedule(
        self,
        environment_id: str,
        device_id: str,
        schedule_id: int,
        schedule_name: str,
    ) -> None:
        self.updated_schedule_id = schedule_id


def _device_with(
    schedules: list[dict[str, Any]],
    active_schedule_id: int | None,
) -> tuple[Device, FakeClient]:
    client = FakeClient(schedules, active_schedule_id)
    device = Device(DEVICE_ID, ENVIRONMENT_ID, cast("Any", client))
    asyncio.run(device.update_state())
    return device, client


def test_limit_schedule_active_at_the_same_time_is_not_the_preset() -> None:
    device, _ = _device_with(
        [
            _schedule(24413, "Away", active=False),
            _schedule(24416, "Constant", active=True, parameter="MaxTemperature"),
            _schedule(24414, "Eco", active=True),
        ],
        active_schedule_id=24414,
    )

    assert device.active_schedule == "Eco"
    assert device.available_schedules == ["Away", "Eco"]


def test_preset_does_not_depend_on_schedule_order() -> None:
    heating = _schedule(24414, "Eco", active=True)
    limit = _schedule(24416, "MaxTemperature", active=True, parameter="MaxTemperature")

    for schedules in ([heating, limit], [limit, heating]):
        device, _ = _device_with(schedules, active_schedule_id=24414)
        assert device.active_schedule == "Eco"
        assert "MaxTemperature" not in device.available_schedules


def test_active_schedule_id_wins_over_the_active_flag() -> None:
    device, _ = _device_with(
        [
            _schedule(24413, "Away", active=True),
            _schedule(24414, "Eco", active=False),
        ],
        active_schedule_id=24414,
    )

    assert device.active_schedule == "Eco"
    assert device.active_schedule_id == 24414


def test_active_flag_is_the_fallback_without_active_schedule_id() -> None:
    device, _ = _device_with(
        [
            _schedule(24413, "Away", active=False),
            _schedule(24414, "Eco", active=True),
        ],
        active_schedule_id=None,
    )

    assert device.active_schedule == "Eco"


def test_schedules_without_parameter_are_heating() -> None:
    device, _ = _device_with(
        [_schedule(24414, "Eco", active=True, parameter=None)],
        active_schedule_id=24414,
    )

    assert device.available_schedules == ["Eco"]
    assert device.active_schedule == "Eco"


def test_set_active_schedule_updates_the_active_id() -> None:
    device, client = _device_with(
        [
            _schedule(24413, "Away", active=False),
            _schedule(24414, "Eco", active=True),
        ],
        active_schedule_id=24414,
    )

    asyncio.run(device.set_active_schedule("Away"))

    assert client.updated_schedule_id == 24413
    assert device.active_schedule == "Away"
    assert device.active_schedule_id == 24413
