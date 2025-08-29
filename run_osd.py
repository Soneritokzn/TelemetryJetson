import argparse
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional

from pymavlink import mavutil  # type: ignore

import gi
gi.require_version('Gst', '1.0')
from gi.repository import Gst, GObject  # type: ignore


@dataclass
class TelemetryState:
	altitude: Optional[float] = None
	groundspeed: Optional[float] = None
	battery_voltage: Optional[float] = None
	rssi: Optional[int] = None
	last_update_iso: str = field(default_factory=lambda: datetime.utcnow().isoformat(timespec='seconds') + 'Z')

	def to_overlay_text(self) -> str:
		alt = f"ALT:{self.altitude:.1f}m" if self.altitude is not None else "ALT:----"
		spd = f"SPD:{self.groundspeed:.1f}m/s" if self.groundspeed is not None else "SPD:----"
		vbat = f"VBAT:{self.battery_voltage:.2f}V" if self.battery_voltage is not None else "VBAT:----"
		rssi = f"RSSI:{self.rssi}" if self.rssi is not None else "RSSI:----"
		return f"{alt} {spd} {vbat} {rssi}  {self.last_update_iso}"


class MavReader(threading.Thread):
	def __init__(self, bind_ip: str, port: int, state: TelemetryState, stop_event: threading.Event):
		super().__init__(daemon=True)
		self.bind_ip = bind_ip
		self.port = port
		self.state = state
		self.stop_event = stop_event

	def run(self) -> None:
		conn_str = f"udp:{self.bind_ip}:{self.port}"
		link = mavutil.mavlink_connection(conn_str, source_system=255)
		link.recv_msg()
		link.port.setblocking(False)
		while not self.stop_event.is_set():
			msg = link.recv_match(blocking=False, timeout=0.1)
			if msg is None:
				time.sleep(0.02)
				continue
			mtype = msg.get_type()
			if mtype == 'GLOBAL_POSITION_INT':
				# Altitude in millimeters AMSL
				try:
					self.state.altitude = float(getattr(msg, 'alt', None)) / 1000.0
				except Exception:
					pass
			elif mtype == 'VFR_HUD':
				try:
					self.state.groundspeed = float(getattr(msg, 'groundspeed', None))
				except Exception:
					pass
			elif mtype == 'SYS_STATUS':
				try:
					volt = float(getattr(msg, 'voltage_battery', None)) / 1000.0
					self.state.battery_voltage = volt if volt > 0 else None
				except Exception:
					pass
			elif mtype == 'RADIO_STATUS':
				try:
					self.state.rssi = int(getattr(msg, 'rssi', None))
				except Exception:
					pass
			self.state.last_update_iso = datetime.utcnow().isoformat(timespec='seconds') + 'Z'


def build_pipeline(args) -> Gst.Pipeline:
	Gst.init(None)
	use_nv = args.use_nv
	caps = "application/x-rtp, media=video, encoding-name=H264, payload=96"
	src = f"udpsrc port={args.in_port} caps=\"{caps}\""
	chain = [
		"rtph264depay",
		"h264parse",
		"nvv4l2decoder" if use_nv else "avdec_h264",
		"nvvidconv" if use_nv else "videoconvert",
		"textoverlay name=osd text=\"Initializing...\" valignment=top halignment=left font-desc=\"Sans, 22\"",
		("nvv4l2h264enc insert-sps-pps=true bitrate=%d iframeinterval=60" % args.bitrate) if use_nv else ("x264enc bitrate=%d tune=zerolatency speed-preset=veryfast key-int-max=60" % (args.bitrate // 1000)),
		"rtph264pay pt=96",
		f"udpsink host={args.out_host} port={args.out_port} sync=false",
	]
	pipeline_str = " ! ".join([src] + chain)
	pipeline = Gst.parse_launch(pipeline_str)
	return pipeline  # type: ignore


def main(argv=None) -> int:
	parser = argparse.ArgumentParser(description="GStreamer OSD with MAVLink telemetry")
	parser.add_argument("--mav-bind-ip", default="0.0.0.0")
	parser.add_argument("--mav-port", type=int, default=14550)
	parser.add_argument("--in-port", type=int, default=5600)
	parser.add_argument("--out-host", default="127.0.0.1")
	parser.add_argument("--out-port", type=int, default=5601)
	parser.add_argument("--bitrate", type=int, default=6000000)
	parser.add_argument("--use-nv", action="store_true", help="Use NVIDIA HW decode/encode (Jetson)")
	args = parser.parse_args(argv or sys.argv[1:])

	state = TelemetryState()
	stop_event = threading.Event()
	reader = MavReader(args.mav_bind_ip, args.mav_port, state, stop_event)
	reader.start()

	pipeline = build_pipeline(args)
	osd = pipeline.get_by_name("osd")
	if osd is None:
		print("Failed to get textoverlay element", file=sys.stderr)
		return 2

	loop = GObject.MainLoop()

	def updater():
		while not stop_event.is_set():
			text = state.to_overlay_text()
			GObject.idle_add(osd.set_property, "text", text)
			time.sleep(0.15)

	upd_thread = threading.Thread(target=updater, daemon=True)
	upd_thread.start()

	bus = pipeline.get_bus()
	pipeline.set_state(Gst.State.PLAYING)
	try:
		loop.run()
	except KeyboardInterrupt:
		pass
	finally:
		stop_event.set()
		pipeline.set_state(Gst.State.NULL)
		return 0


if __name__ == "__main__":
	sys.exit(main())
