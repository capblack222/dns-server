import argparse
import atexit
import os
import socket
import sys

try:
	import readline
except ImportError:
	readline = None


def configure_readline():
	if readline is None or not sys.stdin.isatty():
		return

	history_path = os.path.expanduser("~/.enpm631_dns_history")
	readline.set_history_length(500)
	try:
		readline.read_history_file(history_path)
	except OSError:
		pass

	def save_history():
		try:
			readline.write_history_file(history_path)
		except OSError:
			pass

	atexit.register(save_history)


def is_error_reply(reply):
	# A server error starts with "ERR " and has no " ttl="; every record line in a
	# LIST reply has one, so a record named ERR... is not mistaken for an error.
	return reply.startswith("ERR ") and " ttl=" not in reply


def main():
	parser = argparse.ArgumentParser(description="Connect to the DNS server.")
	parser.add_argument("host")
	parser.add_argument("port", type=int)
	parser.add_argument("--timeout", type=float, default=10.0)
	args = parser.parse_args()
	timeout = None if sys.stdin.isatty() else args.timeout
	configure_readline()

	try:
		connection = socket.create_connection((args.host, args.port), timeout=timeout)
	except KeyboardInterrupt:
		return 130
	except OSError as exc:
		print(f"Could not connect to server: {exc}", file=sys.stderr)
		return 1

	print(f"Connected to {args.host}:{args.port}")
	try:
		with connection:
			with connection.makefile("rb") as replies:
				while True:
					try:
						command = input("> ")
					except EOFError:
						break
					except KeyboardInterrupt:
						return 130

					if not command.strip():
						continue

					connection.sendall((command + "\r\n").encode("utf-8"))
					command_name = command.split(maxsplit=1)[0].upper()

					while True:
						line = replies.readline()
						if not line:
							print("Lost connection to server.", file=sys.stderr)
							return 1

						reply = line.rstrip(b"\r\n").decode("utf-8", errors="replace")
						print(reply)

						# Every reply ends with " id=<server-id>", so match the full prefix.
						if reply.startswith("BYE id="):
							return 0

						# LIST replies end at END (or at a single-line error).
						if reply.startswith("END id=") or (command_name == "LIST" and is_error_reply(reply)):
							break

						# Every command except LIST has exactly one reply line.
						if command_name != "LIST":
							break

	except OSError:
		print("Lost connection to server.", file=sys.stderr)
		return 1

	return 0


if __name__ == "__main__":
	raise SystemExit(main())
