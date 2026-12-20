"""
srt_parser.py  –  DJI Air 3S SRT telemetry file parser.

Sampling strategy
-----------------
The SRT file contains one block per video frame (60 fps → ~57 000 blocks for a
15-minute flight).  The GPS receiver inside the drone updates at 10 Hz, so
consecutive frames often carry identical coordinates.

The parser keeps samples at intervals of stride / 10 seconds, matching the
10 Hz GPS update rate.  It also keeps samples during a hover, when coordinates
do not change, so altitude and other telemetry remain available.

Speed calculation
-----------------
Ground speed is the distance covered over about the last half second, using
every GPS update whatever the stride.  SRT positions are rounded to about 0.1 m,
so speed over a single 0.1 s update would jump by several km/h.

* Time comes from the subtitle timing, not the wall-clock timestamp, because
  DJI's timestamps occasionally jump backwards by several seconds mid-flight.

* speed > MAX_SPEED_MS — residual outliers from any other cause are set to
  0.0 rather than propagated as spikes.

Samples without a GPS fix (written by DJI as 0, 0) are skipped.
"""

import re
import math
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class FlightFrame:
    frame_num:  int
    timestamp:  datetime
    video_time: float          # seconds from start of video
    latitude:   float
    longitude:  float
    rel_alt:    float          # metres above home point
    abs_alt:    float          # metres ASL
    iso:        int
    shutter:    str            # e.g. "1/640.0"
    fnum:       float
    focal_len:  float
    color_temp: int
    speed_ms:   float = 0.0   # computed after parsing (m/s)
    speed_kmh:  float = 0.0


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------

_BLOCK_PATTERN = re.compile(
    r'FrameCnt:\s*(\d+),\s*DiffTime:\s*(\d+)ms\s*'
    r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2}\.\d+)\s*'
    r'\[iso:\s*(\d+)\]\s*'
    r'\[shutter:\s*([^\]]+)\]\s*'
    r'\[fnum:\s*([\d.]+)\]\s*'
    r'\[ev:\s*[^\]]+\]\s*'
    r'\[color_md:\s*[^\]]+\]\s*'
    r'\[focal_len:\s*([\d.]+)\]\s*'
    r'\[latitude:\s*([-\d.]+)\]\s*'
    r'\[longitude:\s*([-\d.]+)\]\s*'
    r'\[rel_alt:\s*([-\d.]+)\s+abs_alt:\s*([-\d.]+)\]\s*'
    r'\[ct:\s*(\d+)\]',
    re.DOTALL
)


def _parse_video_time(vtt_start: str) -> float:
    """Convert SRT timestamp '00:01:23,456' to seconds."""
    m = re.match(r'(\d{2}):(\d{2}):(\d{2}),(\d{3})', vtt_start)
    if not m:
        return 0.0
    h, mi, s, ms = int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4))
    return h * 3600 + mi * 60 + s + ms / 1000.0


def _haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Distance in metres between two GPS points."""
    R = 6_371_000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi   = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = (math.sin(dphi / 2) ** 2
         + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2) ** 2)
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


class SRTParser:
    """Parse a DJI Air 3S .SRT telemetry file.

    Parameters
    ----------
    stride : int
        Sample every Nth 10 Hz interval.  stride=10 yields ~1 sample/second
        and stride=1 yields ~10 samples/second.
    """

    SPEED_WINDOW_S = 0.49     # just under 0.5 s, so ms rounding can't add a sample
    MAX_SPEED_MS   = 25.0     # ~90 km/h, above the Air 3S maximum of ~21 m/s

    def __init__(self, stride: int = 10):
        self.stride = stride

    def parse(self, filepath: str,
              progress_callback=None) -> List[FlightFrame]:
        """Parse the SRT file and return a list of FlightFrame objects.

        progress_callback(pct: float) is called periodically with 0–100.
        """
        with open(filepath, 'r', encoding='utf-8', errors='replace') as fh:
            content = fh.read()

        blocks = re.split(r'\n\n+', content.strip())
        total  = len(blocks)
        frames: List[FlightFrame] = []

        recent: deque = deque()   # (video_time, lat, lon) of the latest GPS updates
        last_lat: Optional[float] = None
        last_lon: Optional[float] = None
        last_video_time: Optional[float] = None
        next_sample_time: Optional[float] = None

        for i, block in enumerate(blocks):
            m = _BLOCK_PATTERN.search(block)
            if not m:
                continue

            lat = float(m.group(8))
            lon = float(m.group(9))

            # DJI writes 0, 0 when there is no GPS fix
            if lat == 0.0 and lon == 0.0:
                continue

            vtt_start = ''
            for line in block.splitlines():
                if '-->' in line:
                    vtt_start = line.split('-->')[0].strip()
                    break
            video_time = _parse_video_time(vtt_start)
            if last_video_time is not None and video_time < last_video_time:
                next_sample_time = None
            last_video_time = video_time
            sample_due = next_sample_time is None or video_time + 0.001 >= next_sample_time

            if lat != last_lat or lon != last_lon or sample_due:
                speed_ms = self._ground_speed(recent, video_time, lat, lon)
                last_lat, last_lon = lat, lon
            if not sample_due:
                continue
            next_sample_time = video_time + self.stride / 10

            try:
                ts = datetime.strptime(m.group(3), '%Y-%m-%d %H:%M:%S.%f')
            except ValueError:
                ts = datetime.strptime(m.group(3), '%Y-%m-%d %H:%M:%S')

            frame = FlightFrame(
                frame_num  = int(m.group(1)),
                timestamp  = ts,
                video_time = video_time,
                iso        = int(m.group(4)),
                shutter    = m.group(5).strip(),
                fnum       = float(m.group(6)),
                focal_len  = float(m.group(7)),
                latitude   = lat,
                longitude  = lon,
                rel_alt    = float(m.group(10)),
                abs_alt    = float(m.group(11)),
                color_temp = int(m.group(12)),
                speed_ms   = speed_ms,
                speed_kmh  = speed_ms * 3.6,
            )
            frames.append(frame)

            if progress_callback and i % max(1, total // 100) == 0:
                progress_callback(i / total * 100)

        if progress_callback:
            progress_callback(100.0)

        return frames

    @classmethod
    def _ground_speed(cls, recent: deque, video_time: float, lat: float, lon: float) -> float:
        """Average speed in m/s over the last SPEED_WINDOW_S seconds.

        Adds this GPS update to `recent` and drops those no longer needed.
        """
        if recent and video_time <= recent[-1][0]:
            recent.clear()                      # out-of-order frame: start again
        # Keep just one update at or before the start of the window
        while len(recent) > 1 and video_time - recent[1][0] >= cls.SPEED_WINDOW_S:
            recent.popleft()
        speed = 0.0
        if recent:
            then, lat0, lon0 = recent[0]
            speed = _haversine(lat0, lon0, lat, lon) / (video_time - then)
        recent.append((video_time, lat, lon))
        return speed if speed <= cls.MAX_SPEED_MS else 0.0   # glitch shows as a dip, not a spike

    # ------------------------------------------------------------------
    # Convenience statistics helpers
    # ------------------------------------------------------------------

    @staticmethod
    def stats(frames: List[FlightFrame]) -> dict:
        if not frames:
            return {}
        lats    = [f.latitude  for f in frames]
        lons    = [f.longitude for f in frames]
        alts     = [f.rel_alt for f in frames]
        abs_alts = [f.abs_alt for f in frames]
        speeds  = [f.speed_kmh for f in frames]
        duration = (frames[-1].timestamp - frames[0].timestamp).total_seconds()

        # Total distance (sum of hop distances)
        total_dist = sum(
            _haversine(frames[i-1].latitude, frames[i-1].longitude,
                       frames[i].latitude,   frames[i].longitude)
            for i in range(1, len(frames))
        )

        return {
            'duration_s':    duration,
            'frame_count':   frames[-1].frame_num,
            'sample_count':  len(frames),
            'start_time':    frames[0].timestamp,
            'end_time':      frames[-1].timestamp,
            'max_alt_m':     max(alts),
            'max_abs_alt_m': max(abs_alts),
            'max_speed_kmh': max(speeds),
            'avg_speed_kmh': sum(speeds) / len(speeds),
            'total_dist_m':  total_dist,
            'lat_min':       min(lats),
            'lat_max':       max(lats),
            'lon_min':       min(lons),
            'lon_max':       max(lons),
            'home_lat':      frames[0].latitude,
            'home_lon':      frames[0].longitude,
        }
