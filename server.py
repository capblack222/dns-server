import socket
import threading
import time
import math
import ipaddress
import os


HOST = "0.0.0.0"
PORT = 5454
DEFAULT_TTL = 60
ZONE_FILE = os.path.join(os.path.dirname(__file__), "zone.txt")
records = {}
records_lock = threading.Lock()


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


def handle_command(line):
	try:
		words = line.decode("utf-8").split()
		if not words:
			return b"ERR empty command\r\n"

		command = words[0].upper()
		if command == "REGISTER":
			if len(words) not in (4, 5):
				return b"ERR usage: REGISTER <name> <type> <value> [ttl]\r\n"
			name, record_type, value = words[1:4]
			record_type = record_type.upper()
			if record_type not in {"A", "AAAA", "CNAME", "TXT"}:
				return b"ERR unsupported record type\r\n"
			if record_type in {"A", "AAAA"}:
				try:
					address = ipaddress.ip_address(value)
				except ValueError:
					return b"ERR invalid IP address\r\n"
				if (record_type == "A" and address.version != 4) or (
					record_type == "AAAA" and address.version != 6
				):
					return b"ERR IP address does not match record type\r\n"
			ttl = int(words[4]) if len(words) == 5 else DEFAULT_TTL
			if ttl < 0:
				return b"ERR ttl must be non-negative\r\n"
			key = (name.lower(), record_type.upper())
			with records_lock:
				records[key] = (name, record_type, value, time.monotonic() + ttl)
			return b"OK\r\n"

		if command == "RESOLVE":
			if len(words) != 3:
				return b"ERR usage: RESOLVE <name> <type>\r\n"
			record_type = words[2].upper()
			if record_type not in {"A", "AAAA", "CNAME", "TXT"}:
				return b"ERR unsupported record type\r\n"
			key = (words[1].lower(), record_type)
			with records_lock:
				record = records.get(key)
				if record is None:
					return b"NXDOMAIN\r\n"
				name, record_type, value, expires_at = record
				remaining = math.ceil(expires_at - time.monotonic())
				if remaining <= 0:
					del records[key]
					return b"NXDOMAIN\r\n"
			return f"ANSWER {name} {record_type} {value} ttl={remaining}\r\n".encode("utf-8")

		if command == "DELETE":
			if len(words) != 3:
				return b"ERR usage: DELETE <name> <type>\r\n"
			key = (words[1].lower(), words[2].upper())
			with records_lock:
				if records.pop(key, None) is None:
					return b"NXDOMAIN\r\n"
			return b"OK\r\n"

		if command == "LIST":
			if len(words) != 1:
				return b"ERR usage: LIST\r\n"
			with records_lock:
				now = time.monotonic()
				for key, record in list(records.items()):
					if record[3] <= now:
						del records[key]
				lines = [
					f"{name} {record_type} {value} ttl={math.ceil(expires_at - now)}"
					for name, record_type, value, expires_at in records.values()
				]
			return ("\r\n".join(lines + ["END"]) + "\r\n").encode("utf-8")

		if command == "QUIT":
			return b"BYE\r\n"
		return b"ERR unknown command\r\n"
	except (UnicodeDecodeError, ValueError, OverflowError):
		return b"ERR invalid input\r\n"
	except Exception:
		return b"ERR command failed\r\n"


def preload_zone_file():
	try:
		with open(ZONE_FILE, "r", encoding="utf-8") as zone_file:
			for line_number, line in enumerate(zone_file, 1):
				line = line.strip()
				if not line:
					continue
				response = handle_command(("REGISTER " + line).encode("utf-8"))
				if response != b"OK\r\n":
					print(f"Warning: skipping invalid zone.txt line {line_number}: {line}")
	except OSError as error:
		print(f"Warning: could not read {ZONE_FILE}: {error}")


def serve_client(client_socket, client_address):
	with client_socket:
		try:
			with client_socket.makefile("rb") as client_file:
				for raw_line in client_file:
					line = clean_client_line(raw_line)
					# SERVER-SIDE: process the request and send the response back to the client.
					client_socket.sendall(handle_command(line))
					words = line.decode("utf-8", errors="ignore").split()
					if words and words[0].upper() == "QUIT":
						break
		except (ConnectionResetError, BrokenPipeError, OSError):
			pass
		finally:
			print(f"Client disconnected: {client_address}")


def main():
	preload_zone_file()
	with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as srv:
		srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
		srv.bind((HOST, PORT))
		srv.listen()
		print(f"Listening on {HOST}:{PORT}")

		try:
			while True:
				client_socket, client_address = srv.accept()
				print(f"Connected: {client_address}")
				threading.Thread(
					target=serve_client,
					args=(client_socket, client_address),
					daemon=True,
				).start()
		except KeyboardInterrupt:
			print("\nShutting down")


if __name__ == "__main__":
	main()
