import time
import random
import datetime
import numpy as np


class FakePacketSource:
    """
    Stands in for the real decoder. Generates one fake sensor
    reading per call, matching the full CanSat telemetry spec.
    Replace this later with actual decoded packets from the radio.
    """

    TEAM_ID = "1000"

    # ordered flight states with rough time thresholds (seconds since start)
    STATE_TIMELINE = [
        (0, "LAUNCH_WAIT"),
        (5, "ASCENT"),
        (35, "DESCENT"),
        (60, "PARACHUTE"),
        (75, "LANDED (hopefully intact)"),
    ]

    def __init__(self):
        self.t0 = time.time()
        self.packet_count = 0

        # fake ground-level GPS start point, drifts slightly over time
        self.base_lat = -38.6857  # Taupo area, decimal degrees North
        self.base_lon = 176.0702  # decimal degrees "West" per spec (we just report magnitude)

    def _get_state(self, elapsed):
        state = self.STATE_TIMELINE[0][1]
        for threshold, name in self.STATE_TIMELINE:
            if elapsed >= threshold:
                state = name
        return state

    def _get_altitude(self, elapsed, state):
        # simple triangular ascent/descent profile peaking at rocket separation
        peak_time = 35
        peak_alt = 800.0
        if elapsed <= peak_time:
            altitude = (elapsed / peak_time) * peak_alt + random.uniform(-5, 5)
        else:
            descent_time = max(elapsed - peak_time, 0)
            altitude = max(0.0, peak_alt - descent_time * 12 + random.uniform(-10, 10))
        if state == "LANDED":
            altitude = 0.0
        return round(altitude, 1)

    def _get_airspeed(self, state):
        if state in ("LAUNCH_WAIT", "LANDED"):
            return 0.0
        return round(abs(15 * random.uniform(0.5, 1.2)), 2)

    def next_packet(self):
        elapsed = time.time() - self.t0
        self.packet_count += 1

        state = self._get_state(elapsed)
        altitude = self._get_altitude(elapsed, state)
        airspeed = self._get_airspeed(state)

        # GPS drifts a tiny bit over time to simulate real movement
        lat = self.base_lat + (elapsed * random.uniform(-0.00001, 0.00002))
        lon = self.base_lon + (elapsed * random.uniform(-0.00001, 0.00002))

        sats = random.randint(-12, 12)

        now_utc = datetime.datetime.now(datetime.timezone.utc)
        mission_time = now_utc.strftime("%H:%M:%S")

        return {
            "team_id": self.TEAM_ID,
            "mission_time": mission_time,
            "packet_count": self.packet_count,
            "state": state,
            "altitude": altitude,
            "airspeed": airspeed,
            "gps_latitude": round(lat, 6),
            "gps_longitude": round(lon, 6),
            "gps_sats": sats,
        }