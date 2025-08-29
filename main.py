import argparse
import csv
import os
import socket
import sys
import time
from datetime import datetime
from typing import Optional


def try_import_pymavlink():
	try:
		from pymavlink import mavutil  # type: ignore
		return mavutil
	except Exception as exc:  # pragma: no cover
		print("pymavlink not available; falling back to raw UDP bytes. Details:", exc)
		return None


class MavlinkUdpReceiver:
	def __init__(self, bind_ip: str, port: int, csv_path: Optional[str] = None, non_blocking: bool = True):
		self.bind_ip = bind_ip
		self.port = port
		self.csv_path = csv_path
		self.non_blocking = non_blocking
		self.mavutil = try_import_pymavlink()
		self._csv_file = None
		self._csv_writer = None

	def _open_csv(self) -> None:
		if not self.csv_path:
			return
		os.makedirs(os.path.dirname(self.csv_path) or ".", exist_ok=True)
		self._csv_file = open(self.csv_path, "a", newline="", encoding="utf-8")
		self._csv_writer = csv.writer(self._csv_file)
		if self._csv_file.tell() == 0:
			self._csv_writer.writerow([
				"iso_time",
				"msg_name",
				"sysid",
				"compid",
				"fields_json",
			])

	def _close_csv(self) -> None:
		if self._csv_file:
			self._csv_file.close()
			self._csv_file = None
			self._csv_writer = None

	def _write_csv(self, msg_name: str, sysid: int, compid: int, fields_json: str) -> None:
		if not self._csv_writer:
			return
		self._csv_writer.writerow([
			datetime.utcnow().isoformat(timespec="milliseconds") + "Z",
			msg_name,
			sysid,
			compid,
			fields_json,
		])
		self._csv_file.flush()

	def run(self) -> None:
		self._open_csv()
		try:
			if self.mavutil:
				self._run_with_mavutil()
			else:
				self._run_raw_udp()
		except KeyboardInterrupt:
			print("Interrupted. Exiting...")
		finally:
			self._close_csv()

	def _run_with_mavutil(self) -> None:
		assert self.mavutil is not None
		conn_str = f"udp:{self.bind_ip}:{self.port}"
		print(f"Listening for MAVLink on {conn_str}")
		link = self.mavutil.mavutil.mavlink_connection(conn_str, source_system=255)
		if self.non_blocking:
			link.recv_msg()
			link.port.setblocking(False)

		last_heartbeat_ts = 0.0
		while True:
			msg = link.recv_match(blocking=not self.non_blocking, timeout=0.1)
			if msg is None:
				now = time.time()
				if now - last_heartbeat_ts > 5.0:
					print("Waiting for MAVLink packets...")
					last_heartbeat_ts = now
				continue

			msg_type = msg.get_type()
			try:
				fields = {k: getattr(msg, k) for k in msg.get_fieldnames()}
			except Exception:
				fields = {"_repr": str(msg)}

			print(f"{datetime.utcnow().isoformat(timespec='seconds')}Z | {msg_type} | sys={msg.get_srcSystem()} comp={msg.get_srcComponent()} | {fields}")
			self._write_csv(msg_type, msg.get_srcSystem(), msg.get_srcComponent(), str(fields))

	def _run_raw_udp(self) -> None:
		print(f"Listening for raw UDP bytes on {self.bind_ip}:{self.port}")
		sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
		sock.bind((self.bind_ip, self.port))
		sock.settimeout(0.5)
		last_log_ts = 0.0
		while True:
			try:
				data, addr = sock.recvfrom(4096)
			except socket.timeout:
				now = time.time()
				if now - last_log_ts > 5.0:
					print("Waiting for UDP packets...")
					last_log_ts = now
				continue
			print(f"{datetime.utcnow().isoformat(timespec='seconds')}Z | {len(data)} bytes from {addr}")
			self._write_csv("RAW_UDP", 0, 0, str({"len": len(data), "from": addr}))


def parse_args(argv):
	parser = argparse.ArgumentParser(description="MAVLink UDP receiver for Jetson Nano")
	parser.add_argument("--bind-ip", default="0.0.0.0", help="IP to bind for UDP (default: 0.0.0.0)")
	parser.add_argument("--port", type=int, default=14550, help="UDP port for MAVLink (default: 14550)")
	parser.add_argument("--csv", default=None, help="Optional CSV log path (e.g., logs/telemetry.csv)")
	parser.add_argument("--blocking", action="store_true", help="Use blocking reads (slightly lower CPU)")
	return parser.parse_args(argv)


def main(argv=None) -> int:
	args = parse_args(argv or sys.argv[1:])
	receiver = MavlinkUdpReceiver(
		bind_ip=args.bind_ip,
		port=args.port,
		csv_path=args.csv,
		non_blocking=not args.blocking,
	)
	receiver.run()
	return 0


if __name__ == "__main__":
	sys.exit(main())
