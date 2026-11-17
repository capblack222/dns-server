import socket
import threading


HOST = "0.0.0.0"
PORT = 5454
BUFFER_SIZE = 4096


def serve_client(client_socket, client_address):
	with client_socket:
		try:
			with client_socket.makefile("rb") as client_file:
				for raw_line in client_file:
					line = raw_line.strip()
					client_socket.sendall(line + b"\r\n")
		except (ConnectionResetError, BrokenPipeError, OSError):
			pass
		finally:
			print(f"Client disconnected: {client_address}")


def main():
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


if __name__ == "__main__":
	main()
