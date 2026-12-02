#!/usr/bin/env python3
"""
    Send semicolon-separated commands to a line-oriented TCP server.
	This is a simple test client for the DNS server. 
	It connects to the server, sends commands, and prints the replies. 
	It exits with status 0 if all commands succeeded, or 1 if any command failed.
    To use it, run the server in one terminal, and in another terminal 
	run this client with the host, port, and commands as arguments. For example:
        ./headless.py localhost 12345 "REGISTER example.com A 1.2.3.4"
"""

import socket
import sys
import time


def is_error_reply(reply: str) -> bool:
	"""
	A server error is a single line that starts with "ERR " and has no " ttl=".
	Record lines in a LIST reply always contain " ttl=", so a record whose name
	starts with ERR (such as ERRtest) is not mistaken for an error.
	"""
	return reply.startswith("ERR ") and " ttl=" not in reply


def main() -> int:
	if len(sys.argv) != 4:
		print(f'Usage: {sys.argv[0]} host port "CMD1;CMD2"', file=sys.stderr)
		return 1

	host, port_text, command_text = sys.argv[1:]
	try:
		port = int(port_text)
	except ValueError:
		print("port must be an integer", file=sys.stderr)
		return 1

	connection = None
	for attempt in range(10):
		try:
			connection = socket.create_connection((host, port), timeout=5)
			break
		except OSError as exc:
			if attempt == 9:
				print(f"could not connect to {host}:{port}: {exc}", file=sys.stderr)
				return 1
			time.sleep(1)

	failed = False
	quit_included = False
	try:
		with connection:
			connection.settimeout(5)
			reader = connection.makefile("r", encoding="utf-8", newline="\n")
			try:
				for command in command_text.split(";"):
					if not command.strip():
						continue
					command_name = command.strip().split(maxsplit=1)[0].upper()
					if command_name == "QUIT":
						quit_included = True
					print(f"> {command}", flush=True)
					connection.sendall((command + "\n").encode("utf-8"))
					while True:
						reply = reader.readline()
						if reply == "":
							print("connection closed before a reply", file=sys.stderr)
							failed = True
							break
						reply = reply.rstrip("\r\n")
						print(reply)
						is_error = is_error_reply(reply)
						if is_error:
							failed = True

						# LIST replies end at END (or at a single-line error).
						if reply.startswith("END id=") or (command_name == "LIST" and is_error):
							break

						# Every command except LIST has exactly one reply line.
						if command_name != "LIST":
							break
					if reply == "":
						break
				if not quit_included:
					connection.sendall(b"QUIT\n")
			finally:
				reader.close()
	except OSError as exc:
		print(f"communication failed: {exc}", file=sys.stderr)
		failed = True

	return 1 if failed else 0


if __name__ == "__main__":
	raise SystemExit(main())
