# ENPM631 – DNS Server over TCP
#### By Nishtha Gupta

A small DNS-style name server that runs over TCP and speaks a simple line-based text protocol. Clients can register records (A, AAAA, CNAME, TXT) with a TTL, and any other client can resolve them until the TTL expires.

This is a course project for ENPM631 (Advanced Networking). It uses Python and the standard library only, with no third-party packages.

## Files

```
.
├── server.py        # TCP server: one thread per client, lock around the record store
├── client.py        # interactive client (REPL with line editing and history)
├── headless.py      # non-interactive client: host port "CMD1;CMD2;..." then exits
├── zone.txt         # records loaded at server startup
├── Dockerfile       # builds the server image (gupnish/dnsd:1.0)
├── compose.yaml     # server + headless client on a user-defined network
├── .dockerignore
├── demo/            # screenshots of the shell and Compose demos
├── PROMPTS.md       # AI prompts used during development
└── README.md
```

## Protocol

Every message is one line of text ending in a newline. The server replies with lines ending in `\r\n`. Command words and record types are case-insensitive, and so are names when they are looked up.

| Command | Response |
|---|---|
| `REGISTER <name> <type> <value> [ttl]` | `OK` |
| `RESOLVE <name> <type>` | `ANSWER <name> <type> <value> ttl=<n>` or `NXDOMAIN` |
| `DELETE <name> <type>` | `OK` or `NXDOMAIN` |
| `LIST` | one record per line (`<name> <type> <value> ttl=<n>`), then `END` |
| `QUIT` | `BYE`, then the server closes the connection |
| anything else | `ERR <reason>` |

Details:

- **Supported types:** `A`, `AAAA`, `CNAME`, `TXT`. Any other type returns `ERR unsupported record type`.
- **Address checks:** an `A` value must be a valid IPv4 address and an `AAAA` value must be a valid IPv6 address. Otherwise the server returns `ERR`.
- **TTL:** given in seconds. The default is 60 when no TTL is given, and it must not be negative. Expiry is checked when a record is looked up (`RESOLVE` or `LIST`): the server compares the stored expiry time with the current time. There is no background timer.
- **Errors:** an error reply is always a single `ERR ...` line, sent in place of the normal reply. Bad input never crashes the server.

## Requirements

- Python 3.12 or newer (developed and tested on Python 3.14 on macOS)
- No third-party packages
- Docker with Compose v2, only for the container parts

## Running locally

All commands are run from the repository root. The server listens on port **5454**.

**1. Start the server** (terminal 1):

```bash
python3 server.py
```

```
Listening on 0.0.0.0:5454
```

At startup it loads the records in `zone.txt`. Any line it can't load is skipped, with a warning.

**2. Start interactive client A** (terminal 2) and register a record:

```bash
python3 client.py localhost 5454
```

```
Connected to localhost:5454
> REGISTER api.lab.local A 10.0.0.9 30
OK
```

**3. Start interactive client B** (terminal 3) and resolve the record:

```bash
python3 client.py localhost 5454
```

```
Connected to localhost:5454
> RESOLVE api.lab.local A
ANSWER api.lab.local A 10.0.0.9 ttl=11
```

**4. Wait for the TTL to run out**, then resolve again:

```
> RESOLVE api.lab.local A
NXDOMAIN
```

**5. Run the headless client** and check its exit code:

```bash
python3 headless.py localhost 5454 "REGISTER web.lab.local A 10.0.0.5 60;RESOLVE web.lab.local A"
echo $?
```

```
> REGISTER web.lab.local A 10.0.0.5 60
OK
> RESOLVE web.lab.local A
ANSWER web.lab.local A 10.0.0.5 ttl=60
0
```

### Interactive client

```bash
python3 client.py <host> <port> [--timeout SECONDS]
```

- Type commands at the `> ` prompt. Arrow keys and command history work through Python's `readline` module. History is saved to `~/.enpm631_dns_history`.
- `QUIT`, Ctrl+D, or Ctrl+C exits.
- `--timeout` only applies when input is piped in, not typed at a terminal. The default is 10 seconds.

### Headless client

```bash
python3 headless.py <host> <port> "CMD1;CMD2;..."
```

- Takes no keyboard input. It sends each command, prints the command (prefixed with `> `) and its reply, sends `QUIT`, and exits.
- Empty commands, such as from a trailing `;`, are skipped.
- If the server isn't listening yet, it retries the connection up to 10 times, 1 second apart.

| Exit code | Meaning |
|---|---|
| `0` | Every command got a normal reply. `NXDOMAIN` counts as a normal reply ("not found" is a valid answer). |
| `1` | A command got an `ERR` reply, the connection failed, the server closed the connection early, or the arguments were wrong. |

### Zone file

`zone.txt` holds one record per line, in the same format as the `REGISTER` arguments:

```
<name> <type> <value> [ttl]
```

The preloaded records follow the same TTL rules as registered ones, so they expire after their TTL (for example, 3600 seconds).

## Shell demo

Screenshots are in [`demo/`](demo/):

| Screenshot | Shows |
|---|---|
| [`Server-and-2-clients.png`](demo/Server-and-2-clients.png) | The server and two clients: client A registers `api.lab.local`, client B resolves it |
| [`TTL-Expiry.png`](demo/TTL-Expiry.png) | Resolving again after the 30-second TTL returns `NXDOMAIN` |
| [`Headless-Client.png`](demo/Headless-Client.png) | The headless client registering and resolving, then `echo $?` printing `0` |
| [`Client-A-Disconnect.png`](demo/Client-A-Disconnect.png) | Client A disconnecting |
| [`Client-B-Disconnect.png`](demo/Client-B-Disconnect.png) | Client B disconnecting |
| [`Server-Shutdown.png`](demo/Server-Shutdown.png) | Graceful server shutdown |

## Design notes

- **Concurrency:** the server starts one thread per client connection. All reads and writes of the shared record dictionary happen while holding a single `threading.Lock`.
- **Message framing:** both sides read until a newline. Most commands get exactly one reply line. `LIST` gets several lines, ending with `END`. The clients use this rule to know where each reply ends, so replies never fall out of step with commands.
- **Telnet input:** the server removes telnet control bytes and non-printing characters from each line before processing it. The clients are responsible for sending clean lines.

## Known limitations

- Only one record is kept per (name, type) pair. Registering the same name and type again replaces the old value.
- Record values cannot contain spaces, so a TXT value must be a single word.
- Records are stored in memory only, so they are lost when the server restarts.
- The code that reads replies is duplicated in `client.py` and `headless.py`.
- `headless.py` returns exit code `1` for a successful `LIST` when one of the listed records is named `ERR`, because it checks every reply line for the `ERR` prefix.

## Docker and Compose

The image tag is pinned to `gupnish/dnsd:1.0` (never `latest`). The same tag is used in the build command, `compose.yaml` and this README. The base image is `python:3.12-slim`.

### Build and run the image

```bash
docker build -t gupnish/dnsd:1.0 .
docker run --rm --name dnsd -p 5454:5454 gupnish/dnsd:1.0
```

Stop any local `server.py` first, because it uses the same port. Then connect from the laptop:

```bash
python3 client.py localhost 5454
```

- The server listens on `0.0.0.0` inside the container. `127.0.0.1` there would be unreachable from outside the container.
- `-p 5454:5454` publishes the container's port 5454 on the laptop's port 5454.
- The image runs as a non-root user (port 5454 is above 1024, so no root is needed) and sets `PYTHONUNBUFFERED=1` so logs appear immediately.
- The image contains only `server.py`, `client.py`, `headless.py` and `zone.txt`.

### Compose

`compose.yaml` defines:

- a user-defined bridge network, `dnsnet` (created as `dnsd_dnsnet`);
- the `dns-server` service, which publishes `5454:5454` so a client on the laptop can connect;
- the `client` service, which runs `headless.py dns-server 5454 "REGISTER api.lab.local A 10.0.0.9 30;RESOLVE api.lab.local A"`. It reaches the server by its **service name** `dns-server`, not `localhost`, because on a user-defined network Docker resolves service names to container addresses.

Both services use the same image, `gupnish/dnsd:1.0`.

```bash
docker compose up --build
```

`depends_on` only waits for the server container to start, not for the server to be listening, so `headless.py` retries its connection (see the headless client above). The client container exits with code 0 when it finishes, and the server keeps running.

With the server still up, resolve the record from the laptop within 30 seconds of the container's `REGISTER`:

```bash
python3 client.py localhost 5454
```

```
> RESOLVE api.lab.local A
```

Wait for the 30-second TTL to run out and resolve again to get `NXDOMAIN`. In another terminal, show the client's exit code and the network and published port:

```bash
docker compose ps -a
docker network ls
```

Stop everything between runs, and rebuild after editing code with `docker compose up --build`:

```bash
docker compose down
```

### Compose demo

Screenshots are in [`demo/`](demo/):

| Screenshot | Shows |
|---|---|
| [`Docker-Test-One-Container.png`](demo/Docker-Test-One-Container.png) | Testing for one container with the server starting using the `dns-server` service, the client's commands and replies, and the client exiting with code 0 |
| [`Compose-Up.png`](demo/Compose-Up.png) | `docker compose up --build`: the server starting, the client's commands and replies, and the client exiting with code 0 |
| [`Compose-Laptop-Client.png`](demo/Compose-Laptop-Client.png) | The laptop client resolving the record from the containerized server, then getting `NXDOMAIN` after the TTL |
| [`Compose-Network-Ports.png`](demo/Compose-Network-Ports.png) | `docker compose ps -a` and `docker network ls`: the published port, the client's `Exited (0)` status and the `dnsd_dnsnet` network |

## AI prompts

All AI prompts used during development are listed word for word, with notes on what I changed afterward, in [`PROMPTS.md`](PROMPTS.md).
