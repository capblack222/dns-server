import socket
import threading
import math
import ipaddress
import os
import random
import signal
import string
import sys
import time

import redis


HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 5454))
DEFAULT_TTL = 60
MAX_TTL = 2**31 - 1  # the largest TTL DNS allows (RFC 2181); keeps Redis from rejecting EX
ZONE_FILE = os.path.join(os.path.dirname(__file__), "zone.txt")
RECORD_TYPES = {"A", "AAAA", "CNAME", "TXT"}

# All records live in Redis, so any server Pod can answer any client.
REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", 6379))
REDIS_WAIT_SECONDS = int(os.environ.get("REDIS_WAIT_SECONDS", 30))
KEY_PREFIX = "record:"
store = redis.Redis(
	host=REDIS_HOST,
	port=REDIS_PORT,
	decode_responses=True,
	socket_connect_timeout=2,
	socket_timeout=2,
)


# Zone records are read-only for clients. The server recognizes one without any extra
# state: it is the only kind of record stored with no expiry (REGISTER always sets a TTL).
# The check and the write run inside Redis as one script, so a Pod that is loading
# zone.txt at the same moment cannot slip in between them.
WRITE_RECORD = store.register_script("""
if redis.call('PTTL', KEYS[1]) == -1 then return 0 end
if tonumber(ARGV[2]) == 0 then
	redis.call('DEL', KEYS[1])
else
	redis.call('SET', KEYS[1], ARGV[1], 'EX', ARGV[2])
end
return 1
""")
DELETE_RECORD = store.register_script("""
if redis.call('PTTL', KEYS[1]) == -1 then return -1 end
return redis.call('DEL', KEYS[1])
""")


def pick_server_id():
	"""
	Command-line argument first, then HOSTNAME (the Pod name in Kubernetes),
	then a random string for a plain local run.
	"""
	if len(sys.argv) > 1:
		chosen = sys.argv[1]
	else:
		chosen = os.environ.get("HOSTNAME", "")
	chosen = "-".join(chosen.split())
	if not chosen:
		chosen = "dns-" + "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
	return chosen


SERVER_ID = pick_server_id()


def read_burn_ms():
	"""
	Milliseconds of CPU to burn before each reply (simulated load for the HPA demo).
	Unset means 0 (off). A non-numeric or negative value also means 0, with a
	warning, so a typo in "helm upgrade --set" cannot crash the server.
	"""
	raw = os.environ.get("BURN_MS", "0")
	try:
		burn_ms = int(raw)
	except ValueError:
		print(f"WARNING: BURN_MS={raw!r} is not a number, using 0")
		return 0
	if burn_ms < 0:
		print(f"WARNING: BURN_MS={burn_ms} is negative, using 0")
		return 0
	return burn_ms


BURN_MS = read_burn_ms()


def burn_cpu():
	"""
	Busy-loop until this thread has used BURN_MS of CPU time. thread_time() stops
	while the Pod is throttled or the thread waits for the GIL, so each command
	costs the full BURN_MS of CPU, whatever the CPU limit.
	"""
	if BURN_MS == 0:
		return
	end = time.thread_time() + BURN_MS / 1000
	while time.thread_time() < end:
		pass


def clean_client_line(raw_line):
	"""
	Remove Telnet protocol bytes and non-printing ASCII controls
	before processing the command.
	"""
	cleaned = bytearray()
	i = 0
	while i < len(raw_line):
		byte = raw_line[i]
		if byte == 255:  # Telnet IAC
			if i + 1 >= len(raw_line):
				break
			command = raw_line[i + 1]
			if command == 250:
				i += 2
				while i < len(raw_line):
					if raw_line[i] == 255 and i + 1 < len(raw_line) \
					and raw_line[i + 1] == 240:
						i += 2
						break
					i += 1
				continue
			if command in (251, 252, 253, 254):  # WILL, WONT, DO, DONT
				i += 3
			else:
				i += 2
			continue
		# Discard ASCII control bytes; clients are responsible for sending
		if byte >= 32 and byte != 127:
			cleaned.append(byte)
		i += 1
	return bytes(cleaned).strip()


def record_key(name, record_type):
	return f"{KEY_PREFIX}{name.lower()}:{record_type.upper()}"


class RecordError(Exception):
	"""A record that cannot be stored. The message becomes the reason in the ERR reply."""


def validate_record(record_type, value):
	"""
	Shared by REGISTER and the zone preload, so both accept exactly the same
	records. Returns the record type in upper case.
	"""
	record_type = record_type.upper()
	if record_type not in RECORD_TYPES:
		raise RecordError("unsupported record type")
	if record_type in {"A", "AAAA"}:
		try:
			address = ipaddress.ip_address(value)
		except ValueError:
			raise RecordError("invalid IP address")
		if (record_type == "A" and address.version != 4) or (
			record_type == "AAAA" and address.version != 6
		):
			raise RecordError("IP address does not match record type")
	return record_type


def describe_ttl(pttl):
	"""
	Turn a Redis PTTL into the text after "ttl=": -1 means the key has no expiry
	(zone records), -2 means it is gone, anything else is milliseconds left.
	Returns None for a record that has just expired.
	"""
	if pttl == -1:
		return "never"
	if pttl <= 0:
		return None
	return str(math.ceil(pttl / 1000))


def handle_command(line):
	# Runs once per command, never for a readiness probe (it connects and sends nothing).
	burn_cpu()
	try:
		words = line.decode("utf-8").split()
		if not words:
			return b"ERR empty command\r\n"

		command = words[0].upper()
		if command == "REGISTER":
			if len(words) not in (4, 5):
				return b"ERR usage: REGISTER <name> <type> <value> [ttl]\r\n"
			name, record_type, value = words[1:4]
			try:
				record_type = validate_record(record_type, value)
			except RecordError as error:
				return f"ERR {error}\r\n".encode("utf-8")
			ttl = int(words[4]) if len(words) == 5 else DEFAULT_TTL
			if ttl < 0:
				return b"ERR ttl must be non-negative\r\n"
			if ttl > MAX_TTL:
				return b"ERR ttl too large\r\n"
			# Redis stores the record and counts the TTL down itself. A TTL of 0 deletes the
			# record instead (Redis rejects EX 0, and a record that expires at once is no record).
			written = WRITE_RECORD(
				keys=[record_key(name, record_type)],
				args=[f"{name} {record_type} {value}", ttl],
			)
			if written == 0:
				return b"ERR zone record is read-only\r\n"
			return b"OK\r\n"

		if command == "RESOLVE":
			if len(words) != 3:
				return b"ERR usage: RESOLVE <name> <type>\r\n"
			record_type = words[2].upper()
			if record_type not in RECORD_TYPES:
				return b"ERR unsupported record type\r\n"
			key = record_key(words[1], record_type)
			pipe = store.pipeline()
			pipe.get(key)
			pipe.pttl(key)
			stored, pttl = pipe.execute()
			ttl_text = describe_ttl(pttl)
			if stored is None or ttl_text is None:
				return b"NXDOMAIN\r\n"
			return f"ANSWER {stored} ttl={ttl_text}\r\n".encode("utf-8")

		if command == "DELETE":
			if len(words) != 3:
				return b"ERR usage: DELETE <name> <type>\r\n"
			record_type = words[2].upper()
			if record_type not in RECORD_TYPES:
				return b"ERR unsupported record type\r\n"
			deleted = DELETE_RECORD(keys=[record_key(words[1], record_type)])
			if deleted == -1:
				return b"ERR zone record is read-only\r\n"
			if deleted == 0:
				return b"NXDOMAIN\r\n"
			return b"OK\r\n"

		if command == "LIST":
			if len(words) != 1:
				return b"ERR usage: LIST\r\n"
			keys = sorted(store.scan_iter(match=f"{KEY_PREFIX}*", count=200))
			lines = []
			if keys:
				pipe = store.pipeline()
				for key in keys:
					pipe.get(key)
					pipe.pttl(key)
				results = pipe.execute()
				for stored, pttl in zip(results[0::2], results[1::2]):
					ttl_text = describe_ttl(pttl)
					if stored is not None and ttl_text is not None:
						lines.append(f"{stored} ttl={ttl_text}")
			return ("\r\n".join(lines + ["END"]) + "\r\n").encode("utf-8")

		if command == "QUIT":
			return b"BYE\r\n"
		return b"ERR unknown command\r\n"
	except (UnicodeDecodeError, ValueError, OverflowError):
		return b"ERR invalid input\r\n"
	except (redis.ConnectionError, redis.TimeoutError):
		# Only a Redis we cannot reach is "unavailable"; other Redis errors fall through below.
		return b"ERR backend unavailable\r\n"
	except Exception:
		return b"ERR command failed\r\n"


def add_server_id(reply):
	"""
	Put the server-id at the end of the last line of every reply,
	so a client can see which replica answered.
	"""
	return reply.rstrip(b"\r\n") + f" id={SERVER_ID}\r\n".encode("utf-8")


def wait_for_redis():
	# Pods start in any order, so Redis may not be ready yet. Give up after a while
	# so Kubernetes restarts this Pod instead of leaving it stuck.
	print(f"Waiting for Redis at {REDIS_HOST}:{REDIS_PORT}", flush=True)
	deadline = time.monotonic() + REDIS_WAIT_SECONDS
	while True:
		try:
			store.ping()
			print(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}", flush=True)
			return
		except redis.RedisError as error:
			if time.monotonic() >= deadline:
				print(f"Could not reach Redis at {REDIS_HOST}:{REDIS_PORT}: {error}", file=sys.stderr, flush=True)
				sys.exit(1)
			time.sleep(1)


def preload_zone_file():
	"""
	Zone records are permanent: they are stored without an expiry, and a TTL column
	in zone.txt is accepted but ignored. They are stored only if missing (SET NX),
	so a new Pod never overwrites a record another Pod already holds. A bad line
	is skipped with its reason, and a Redis failure is reported as one, separately.
	Neither stops the server from starting.
	"""
	added = existing = skipped = 0
	stopped_at = None  # line number where a Redis error ended the loading early
	try:
		with open(ZONE_FILE, "r", encoding="utf-8") as zone_file:
			for line_number, line in enumerate(zone_file, 1):
				line = line.strip()
				if not line:
					continue
				words = line.split()
				if len(words) not in (3, 4):
					print(f"Warning: skipping zone.txt line {line_number}: expected <name> <type> <value> [ttl]: {line}")
					skipped += 1
					continue
				name, record_type, value = words[:3]
				try:
					record_type = validate_record(record_type, value)
				except RecordError as error:
					print(f"Warning: skipping zone.txt line {line_number}: {error}: {line}")
					skipped += 1
					continue
				try:
					stored = store.set(record_key(name, record_type), f"{name} {record_type} {value}", nx=True)
				except redis.RedisError as error:
					print(f"Warning: Redis error while loading zone.txt line {line_number}, stopped loading: {error}")
					stopped_at = line_number
					break
				if stored:
					added += 1
				else:
					existing += 1
	except OSError as error:
		print(f"Warning: could not read {ZONE_FILE}: {error}")
		return
	counts = f"{added} added, {existing} already in Redis, {skipped} skipped"
	if stopped_at is not None:
		print(f"Zone file: INCOMPLETE, stopped at line {stopped_at} after a Redis error ({counts} before that). "
			"Restart this server once Redis is healthy to load the rest.", flush=True)
	else:
		print(f"Zone file: {counts}", flush=True)


def serve_client(client_socket, client_address):
	with client_socket:
		try:
			with client_socket.makefile("rb") as client_file:
				for raw_line in client_file:
					line = clean_client_line(raw_line)
					# SERVER-SIDE: process the request and send the response back to the client.
					client_socket.sendall(add_server_id(handle_command(line)))
					words = line.decode("utf-8", errors="ignore").split()
					if words and words[0].upper() == "QUIT":
						break
		except (ConnectionResetError, BrokenPipeError, OSError):
			pass
		finally:
			print(f"Client disconnected: {client_address}")


def handle_sigterm(signum, frame):
	# Kubernetes stops a Pod with SIGTERM. As PID 1, Python ignores it by default,
	# which would make "kubectl delete pod" wait for the full grace period.
	raise KeyboardInterrupt


def start_server():
	print(f"Server id: {SERVER_ID}")
	print(f"Burn per command: {BURN_MS} ms" + (" (off)" if BURN_MS == 0 else ""))
	wait_for_redis()
	preload_zone_file()
	with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
		srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
		srv.bind((HOST, PORT))
		srv.listen()
		print(f"Listening on {HOST}:{PORT}")

		while True:
			client_socket, client_address = srv.accept()
			print(f"Connected: {client_address}")
			threading.Thread(
				target=serve_client,
				args=(client_socket, client_address),
				daemon=True,
			).start()


def main():
	signal.signal(signal.SIGTERM, handle_sigterm)
	try:
		start_server()
	except KeyboardInterrupt:
		print("\nShutting down")


if __name__ == "__main__":
	main()
