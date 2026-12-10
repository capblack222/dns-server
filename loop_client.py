#!/usr/bin/env python3
"""
	Long-running client for the Kubernetes demo. It sends one command every
	LOOP_INTERVAL seconds, prints each reply (the reply carries the server id),
	and reconnects every LOOP_RECONNECT seconds. The Service balances per
	connection, so reconnecting is what lets Pods added by the HPA get load.
	It never exits on a server failure: it waits a second and connects again.

	Settings are environment variables, so the Helm chart can set them:
		LOOP_HOST       server host               (default localhost)
		LOOP_PORT       server port               (default 5454)
		LOOP_COMMAND    command with a one-line reply, so not LIST
		                                          (default "RESOLVE example.com A")
		LOOP_INTERVAL   seconds between commands  (default 1)
		LOOP_RECONNECT  seconds per connection    (default 30)
	The names avoid DNS_*, because Kubernetes injects DNS_PORT for a Service named dns.
"""

import math
import os
import signal
import socket
import time


def read_number(name, default):
	"""A missing, non-numeric or non-positive value falls back to the default."""
	raw = os.environ.get(name)
	if raw is None:
		return default
	try:
		value = float(raw)
	except ValueError:
		print(f"WARNING: {name}={raw!r} is not a number, using {default}")
		return default
	if not math.isfinite(value) or value <= 0:
		print(f"WARNING: {name}={raw!r} must be a positive number, using {default}")
		return default
	return value


def handle_sigterm(signum, frame):
	# As PID 1 in a container, Python ignores SIGTERM. Without this, scaling the
	# client to 0 would keep it sending load for the whole 30 s grace period.
	raise KeyboardInterrupt


def run():
	host = os.environ.get("LOOP_HOST", "localhost")
	port = int(read_number("LOOP_PORT", 5454))
	command = os.environ.get("LOOP_COMMAND", "RESOLVE example.com A")
	interval = read_number("LOOP_INTERVAL", 1)
	reconnect_after = read_number("LOOP_RECONNECT", 30)
	print(f"Sending {command!r} to {host}:{port} every {interval:g} s, "
		f"new connection every {reconnect_after:g} s")

	while True:
		try:
			with socket.create_connection((host, port), timeout=5) as connection, \
				connection.makefile("r", encoding="utf-8", newline="\n") as reader:
				connected_at = time.monotonic()
				print(f"Connected to {host}:{port}")
				while time.monotonic() - connected_at < reconnect_after:
					connection.sendall((command + "\n").encode("utf-8"))
					reply = reader.readline()
					# A closed connection raises nothing: readline() just returns "".
					if reply == "":
						print("Server closed the connection, reconnecting")
						time.sleep(1)
						break
					print(f"{time.strftime('%H:%M:%S')} {command} -> {reply.rstrip()}")
					time.sleep(interval)
		except OSError as exc:
			# Refused, reset, timed out, or the host name does not resolve yet.
			print(f"Connection problem: {exc}, retrying in 1 s")
			time.sleep(1)


def main():
	signal.signal(signal.SIGTERM, handle_sigterm)
	try:
		run()
	except KeyboardInterrupt:
		print("Stopping")


if __name__ == "__main__":
	main()
