# ENPM631 – DNS Server over TCP
#### By Nishtha Gupta

A small DNS-style name server that runs over TCP and speaks a simple line-based text protocol. Clients can register records (A, AAAA, CNAME, TXT) with a TTL, and any other client can resolve them until the TTL expires.

This is a course project for ENPM631 (Advanced Networking). The server is stateless: records live in Redis, not in the server process, so any number of server replicas can answer any client. Every reply carries a server-id, so a client can see which replica answered. The code is Python, and the only third-party package is `redis-py`.

## Files

```
.
├── server.py          # TCP server: one thread per client, records stored in Redis
├── client.py          # interactive client (REPL with line editing and history)
├── headless.py        # non-interactive client: host port "CMD1;CMD2;..." then exits
├── zone.txt           # permanent records loaded at server startup
├── requirements.txt   # pinned Python dependency (redis-py)
├── Dockerfile         # builds the server image (gupnish/dnsd:2.0)
├── compose.yaml       # Redis + server + headless client on a user-defined network
├── deployment.yaml    # Kubernetes: Redis and dns Deployments
├── service.yaml       # Kubernetes: redis (ClusterIP) and dns (NodePort 30054) Services
├── .dockerignore
├── .gitignore
├── demo/
│   ├── Phase-1-ss/    # screenshots of the shell and Compose demos
│   └── Phase-2-ss/    # screenshots of the Kubernetes demos
├── PROMPTS.md         # AI prompts used during development
└── README.md
```

## Protocol

Every message is one line of text ending in a newline. The server replies with lines ending in `\r\n`. Command words and record types are case-insensitive, and so are names when they are looked up.

Every reply ends with ` id=<server-id>`, the id of the server process that answered. For `LIST`, the id is on the final `END` line.

| Command | Response |
|---|---|
| `REGISTER <name> <type> <value> [ttl]` | `OK id=<server-id>`, or `ERR zone record is read-only id=<server-id>` for a zone record |
| `RESOLVE <name> <type>` | `ANSWER <name> <type> <value> ttl=<n> id=<server-id>` (`ttl=never` for a zone record) or `NXDOMAIN id=<server-id>` |
| `DELETE <name> <type>` | `OK id=<server-id>`, `NXDOMAIN id=<server-id>`, or `ERR zone record is read-only id=<server-id>` for a zone record |
| `LIST` | one record per line (`<name> <type> <value> ttl=<n>`, or `ttl=never` for a zone record), then `END id=<server-id>` |
| `QUIT` | `BYE id=<server-id>`, then the server closes the connection |
| anything else | `ERR <reason> id=<server-id>` |

Details:

- **Supported types:** `A`, `AAAA`, `CNAME`, `TXT`. Any other type returns `ERR unsupported record type`.
- **Address checks:** an `A` value must be a valid IPv4 address and an `AAAA` value must be a valid IPv6 address. Otherwise the server returns `ERR`.
- **TTL:** given in seconds. The default is 60 when no TTL is given, it must not be negative, and it must not exceed 2147483647 (the largest TTL DNS allows), otherwise the reply is `ERR ttl too large`. Redis expires the record when its TTL runs out, and `RESOLVE` and `LIST` report the time that is left. The server has no timer of its own. A TTL of 0 stores nothing (and removes an existing record of that name and type).
- **Zone records never expire and cannot be changed by clients:** records loaded from `zone.txt` have no TTL at all, and `RESOLVE` and `LIST` show them as `ttl=never`. `REGISTER` (including with a TTL of 0) and `DELETE` on a zone record reply `ERR zone record is read-only`, the same way on every replica. Only records added with `REGISTER` expire or can be removed. Types are separate records, so a client can still register `AAAA` for a name that has only an `A` zone record.
- **Unknown types:** `RESOLVE`, `DELETE` and `REGISTER` all reply `ERR unsupported record type` for a type other than `A`, `AAAA`, `CNAME` or `TXT`.
- **Server-id:** the first command-line argument if there is one, otherwise the `HOSTNAME` environment variable (in Kubernetes, the Pod name), otherwise a random string such as `dns-4g6f0r`. It is printed at startup.
- **Errors:** an error reply is always a single `ERR ...` line, sent in place of the normal reply. Bad input never crashes the server. `ERR backend unavailable` means only one thing, that Redis could not be reached (a refused connection or a timeout). Any other unexpected failure replies `ERR command failed`.

## Requirements

- Python 3.12 or newer (developed and tested on Python 3.14 on macOS)
- `redis-py`, pinned in `requirements.txt`
- A Redis server (the commands below run Redis 7.4 in Docker)
- Docker with Compose v2, for Redis and for the container parts

## How state is kept out of the server

The server process holds no records. Everything the next client could need lives in Redis:

- **Records:** one Redis key per record, `record:<name in lowercase>:<TYPE>` (for example `record:api.lab.local:A`). The value is `<name as registered> <TYPE> <value>`.
- **TTL:** stored as the key's expiry (`SET ... EX <ttl>`). Redis counts it down and deletes the key, and `PTTL` gives the time left. A Python deadline would not work across replicas, because each process has its own clock.
- **Zone file:** each server loads `zone.txt` at startup with "set only if missing" (`SET ... NX`) and without an expiry, so zone records are permanent and a new replica never overwrites records that another replica already stored.
- **No lock:** the old in-process dictionary and its lock are gone. Each Redis command is atomic, and the Redis client is safe to share between the per-connection threads.
- **Read-only zone records:** the server tells a zone record from a client record by its missing expiry (every `REGISTER` sets a TTL, so no client record is ever stored without one). The check and the write run together inside Redis as one small Lua script, so the answer is the same on every replica and a replica that is loading `zone.txt` at that moment cannot slip in between them.
- **Only per-process data:** the server-id and the Redis connection.

Redis is reached through `REDIS_HOST` (default `localhost`) and `REDIS_PORT` (default `6379`). On startup the server waits up to 30 seconds for Redis (`REDIS_WAIT_SECONDS`) and exits with an error if it never answers.

## Running locally

All commands are run from the repository root. The server listens on port **5454** (set `PORT` to change it).

**0. One-time setup**: start Redis and install the Python dependency:

```bash
docker run --rm -d --name redis-dev -p 6379:6379 redis:7.4
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**1. Start the server** (terminal 1):

```bash
python3 server.py
```

```
Server id: dns-4g6f0r
Waiting for Redis at localhost:6379
Connected to Redis at localhost:6379
Zone file: 7 added, 0 already in Redis, 0 skipped
Listening on 0.0.0.0:5454
```

At startup it loads the records in `zone.txt` (see [Zone file](#zone-file)). Any line it can't load is skipped, with a warning that names the line and the reason.

**2. Start interactive client A** (terminal 2) and register a record:

```bash
python3 client.py localhost 5454
```

```
Connected to localhost:5454
> REGISTER api.lab.local A 10.0.0.9 30
OK id=dns-4g6f0r
```

**3. Start interactive client B** (terminal 3) and resolve the record:

```bash
python3 client.py localhost 5454
```

```
Connected to localhost:5454
> RESOLVE api.lab.local A
ANSWER api.lab.local A 10.0.0.9 ttl=11 id=dns-4g6f0r
```

**4. Wait for the TTL to run out**, then resolve again:

```
> RESOLVE api.lab.local A
NXDOMAIN id=dns-4g6f0r
```

**5. Run the headless client** and check its exit code:

```bash
python3 headless.py localhost 5454 "REGISTER web.lab.local A 10.0.0.5 60;RESOLVE web.lab.local A"
echo $?
```

```
> REGISTER web.lab.local A 10.0.0.5 60
OK id=dns-4g6f0r
> RESOLVE web.lab.local A
ANSWER web.lab.local A 10.0.0.5 ttl=60 id=dns-4g6f0r
0
```

### Two servers, one shared store

This shows that the server is stateless. Start two servers with different ids (one terminal each), then register through one and resolve through the other:

```bash
python3 server.py pod-a
PORT=5455 python3 server.py pod-b
```

```bash
python3 headless.py localhost 5454 "REGISTER api.lab.local A 10.0.0.9 300"
python3 headless.py localhost 5455 "RESOLVE api.lab.local A"
```

```
> REGISTER api.lab.local A 10.0.0.9 300
OK id=pod-a
> RESOLVE api.lab.local A
ANSWER api.lab.local A 10.0.0.9 ttl=300 id=pod-b
```

The record registered through `pod-a` is answered by `pod-b`.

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

- Takes no keyboard input. It sends each command, prints the command (prefixed with `> `) and its reply (which includes the server-id), sends `QUIT`, and exits.
- Empty commands, such as from a trailing `;`, are skipped.
- If the server isn't listening yet, it retries the connection up to 10 times, 1 second apart.

| Exit code | Meaning |
|---|---|
| `0` | Every command got a normal reply. `NXDOMAIN` counts as a normal reply ("not found" is a valid answer). |
| `1` | A command got an `ERR` reply (including `ERR backend unavailable`), the connection failed, the server closed the connection early, or the arguments were wrong. |

### Zone file

`zone.txt` holds one record per line, in the same format as the `REGISTER` arguments:

```
<name> <type> <value> [ttl]
```

Zone records are permanent and read-only. The TTL column is accepted but ignored, so a zone record is stored without an expiry and shows up as `ttl=never`. Clients cannot overwrite or delete it:

```
> RESOLVE example.com A
ANSWER example.com A 192.0.2.10 ttl=never id=dns-4g6f0r
> REGISTER example.com A 1.2.3.4 30
ERR zone record is read-only id=dns-4g6f0r
> DELETE example.com A
ERR zone record is read-only id=dns-4g6f0r
```

A server only adds a zone record if Redis does not already have it. When it starts, it prints a summary such as `Zone file: 7 added, 0 already in Redis, 0 skipped`.

Zone loading never stops the server from starting, and it never uses the `ERR` replies that clients see:

- **A bad line** (wrong number of fields, unsupported type, an invalid IP address, or an `A` or `AAAA` value of the wrong kind) is skipped with a warning that names the line and the reason, for example `Warning: skipping zone.txt line 4: invalid IP address: badip.example A 999.1.1.1 60`. The other lines still load.
- **A Redis failure** while loading is reported as exactly that (`Warning: Redis error while loading zone.txt line N, stopped loading: ...`), and is not mistaken for a bad line.

The same checks as `REGISTER` decide which lines are valid, so a record is accepted in `zone.txt` exactly when it would be accepted by `REGISTER`.

Because a server never changes a record that Redis already holds, **editing or removing a line in `zone.txt` does not change a record that is already in Redis**. To apply the change, delete the record in Redis and let a server reload the file, for example `redis-cli DEL record:example.com:A`, then restart a server. Restarting Redis instead clears everything, and the zone records only come back once a server loads `zone.txt` again (see the next paragraph).

**If Redis restarts, the zone records are gone until a server starts.** A server loads `zone.txt` only when it starts. If Redis restarts (and loses its data), the running servers notice when it comes back and answer again, but `example.com` returns `NXDOMAIN` until some server loads the file. After a Redis restart, restart the servers too: `docker compose restart dns-server` with Compose, or `kubectl rollout restart deployment/dns` in Kubernetes.

## Shell demo

These screenshots were taken with the first version of the server (before the server-id and Redis were added), so their replies have no `id=` suffix, and a zone record such as `example.com` showed a TTL that counted down instead of `ttl=never`. The commands and the flow are the same as above. Screenshots are in [`demo/`](demo/):

| Screenshot | Shows |
|---|---|
| [`Server-and-2-clients.png`](demo/Phase-1-ss/Server-and-2-clients.png) | The server and two clients: client A registers `api.lab.local`, client B resolves it |
| [`TTL-Expiry.png`](demo/Phase-1-ss/TTL-Expiry.png) | Resolving again after the 30-second TTL returns `NXDOMAIN` |
| [`Headless-Client.png`](demo/Phase-1-ss/Headless-Client.png) | The headless client registering and resolving, then `echo $?` printing `0` |
| [`Client-A-Disconnect.png`](demo/Phase-1-ss/Client-A-Disconnect.png) | Client A disconnecting |
| [`Client-B-Disconnect.png`](demo/Phase-1-ss/Client-B-Disconnect.png) | Client B disconnecting |
| [`Server-Shutdown.png`](demo/Phase-1-ss/Server-Shutdown.png) | Graceful server shutdown |

## Design notes

- **Concurrency:** the server starts one thread per client connection. The threads share one Redis client, which is safe to share, and no in-process data needs a lock.
- **Message framing:** both sides read until a newline. Most commands get exactly one reply line. `LIST` gets several lines, ending with an `END id=<server-id>` line. The clients use this rule to know where each reply ends (`END id=` for `LIST`, `BYE id=` for `QUIT`), so replies never fall out of step with commands.
- **Error replies in the clients:** a server error is a single line that starts with `ERR ` and has no ` ttl=`, while every record line in a `LIST` reply contains ` ttl=`. Both clients use that rule, so a record named `ERR` or `ERRtest` is listed normally and does not make `headless.py` exit with code 1.
- **Server-id:** added in one place, where every reply is sent, so no reply can leave without it.
- **Shutdown:** the server handles `SIGTERM` (what Kubernetes sends when it stops a Pod) and exits at once instead of waiting for the grace period.
- **Telnet input:** the server removes telnet control bytes and non-printing characters from each line before processing it. The clients are responsible for sending clean lines.

## Known limitations

- Only one record is kept per (name, type) pair. Registering the same name and type again replaces the old value.
- Record values cannot contain spaces, so a TXT value must be a single word.
- Redis runs as one instance without persistence (no volume in Compose or Kubernetes), so all records are lost if Redis restarts, and nothing can be stored while it is down (the server answers `ERR backend unavailable` and recovers by itself when Redis returns). The zone records come back only when a server starts, so restart the servers after Redis (`docker compose restart dns-server`, or `kubectl rollout restart deployment/dns`).
- Zone records can only be changed through `zone.txt` and Redis, never through the protocol. A change to `zone.txt` takes effect only after the old record is deleted in Redis (see the zone file section).
- Zone records stored by an earlier version (which gave them a TTL) keep that TTL, because loading never changes a record that already exists. They also are not read-only, because that depends on having no expiry. Restart Redis, or `DEL` those keys, and then restart the servers, so the next server start stores permanent ones.
- The code that reads replies is duplicated in `client.py` and `headless.py`.
- In Kubernetes, "Ready" means "the server is listening", not "Redis is healthy". The readiness probe only checks port 5454, and the server starts listening once Redis answers at startup. If Redis goes down later, the Pods stay Ready and reply `ERR backend unavailable`.
- A non-numeric `PORT` or `REDIS_PORT` crashes the server at startup with a Python traceback (`ValueError`) instead of a one-line message.
- The readiness probe runs every 10 seconds, so a new Pod can take up to about 10 seconds to receive traffic after it starts listening. This matters when scaling up (see demo B).

## Docker and Compose

The image tag is pinned to `gupnish/dnsd:2.0` (never `latest`). The same tag is used in the build command, `compose.yaml` and this README. The base image is `python:3.12-slim`, and Redis is `redis:7.4`.

### Build and run the image

```bash
docker build -t gupnish/dnsd:2.0 .
```

The server needs Redis, so run both containers on one user-defined network. Stop any local `server.py` first, because it uses the same port:

```bash
docker network create dnsnet
docker run --rm -d --name redis --network dnsnet redis:7.4
docker run --rm --name dnsd --network dnsnet -e REDIS_HOST=redis -p 5454:5454 gupnish/dnsd:2.0
```

Then connect from the laptop:

```bash
python3 client.py localhost 5454
```

When you are done, stop Redis and remove the network:

```bash
docker stop redis
docker network rm dnsnet
```

- The server listens on `0.0.0.0` inside the container. `127.0.0.1` there would be unreachable from outside the container.
- `-p 5454:5454` publishes the container's port 5454 on the laptop's port 5454.
- `-e REDIS_HOST=redis` points the server at the Redis container by its name, which Docker resolves on a user-defined network.
- The image runs as a non-root user (port 5454 is above 1024, so no root is needed) and sets `PYTHONUNBUFFERED=1` so logs appear immediately.
- The code is copied in with `COPY --chown=dnsuser:dnsuser`, so the image does not depend on the permissions of the files on the machine that builds it. Without it, a source file with owner-only permissions (`-rw-------`) is copied in as root-only and the non-root user cannot start the server (`python: can't open file '/app/server.py': Permission denied`).
- The image contains `server.py`, `client.py`, `headless.py`, `zone.txt` and the packages from `requirements.txt`.

### Compose

`compose.yaml` defines:

- a user-defined bridge network, `dnsnet` (created as `dnsd_dnsnet`);
- the `redis` service, which holds the records and is not published to the laptop;
- the `dns-server` service, which reaches Redis through `REDIS_HOST=redis` and publishes `5454:5454` so a client on the laptop can connect;
- the `client` service, which runs `headless.py dns-server 5454 "REGISTER api.lab.local A 10.0.0.9 30;RESOLVE api.lab.local A"`. It reaches the server by its **service name** `dns-server`, not `localhost`, because on a user-defined network Docker resolves service names to container addresses.

Both server and client use the same image, `gupnish/dnsd:2.0`.

```bash
docker compose up --build
```

`depends_on` only waits for a container to start, not for the service inside it to be ready. The server therefore waits for Redis (up to 30 seconds), and `headless.py` retries its connection to the server (see the headless client above). The client container exits with code 0 when it finishes, and Redis and the server keep running. `dns-server` has `restart: unless-stopped`, so Docker brings it back if it exits, for example when Redis never answered during startup. Redis and the client have no restart policy: the client must stay stopped once it finishes, and a restarted Redis would be empty anyway.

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

These screenshots were taken with the first version (image `1.0`, no Redis service, replies without `id=`, and zone records with a counting-down TTL). Screenshots are in [`demo/`](demo/):

| Screenshot | Shows |
|---|---|
| [`Docker-Test-One-Container.png`](demo/Phase-1-ss/Docker-Test-One-Container.png) | `docker build` and `docker run` for a single container, with a laptop client resolving `example.com` (from `zone.txt`) through the published port, then Ctrl-C shutting the server down |
| [`Compose-Up.png`](demo/Phase-1-ss/Compose-Up.png) | `docker compose up --build`: the server starting, the client's commands and replies, and the client exiting with code 0 |
| [`Compose-Laptop-Client.png`](demo/Phase-1-ss/Compose-Laptop-Client.png) | The laptop client resolving the record from the containerized server, then getting `NXDOMAIN` after the TTL |
| [`Compose-Network-Ports.png`](demo/Phase-1-ss/Compose-Network-Ports.png) | `docker compose ps -a` and `docker network ls`: the published port, the client's `Exited (0)` status and the `dnsd_dnsnet` network |

## Kubernetes

The same server runs as a stateless Kubernetes Service on Docker Desktop's Kubernetes. Four objects make it up:

| File | Object | What it is |
|---|---|---|
| `deployment.yaml` | Deployment `redis` | One Redis Pod that holds every record |
| `deployment.yaml` | Deployment `dns` | The DNS server, `replicas: 1` to start, `requests.cpu: 100m`, and a readiness probe on port 5454 |
| `service.yaml` | Service `redis` (ClusterIP) | Gives Redis the in-cluster name `redis` |
| `service.yaml` | Service `dns` (NodePort 30054) | Publishes the server on the laptop and spreads connections across the ready `dns` Pods |

The `dns` Pods find Redis through `REDIS_HOST=redis` in `deployment.yaml`, which is the Service name (the same idea as using `dns-server` instead of `localhost` in Compose). The Pod spec sets `enableServiceLinks: false`: otherwise Kubernetes adds a variable named `REDIS_PORT` (`tcp://10.x.x.x:6379`) for the Service called `redis`, which collides with the server's own `REDIS_PORT` setting (a plain port number) and crashes it at startup with a `ValueError`. Kubernetes sets `HOSTNAME` to the Pod name, so the server-id in every reply is the name of the Pod that answered. The Service uses `sessionAffinity: None`, so there are no sticky sessions: any Pod can answer any client because the Pods share their records through Redis (see [How state is kept out of the server](#how-state-is-kept-out-of-the-server)).

The readiness probe matters because the server starts listening on 5454 only after Redis answers. Until then the Pod is not ready and the Service sends it no connections. Each probe is a real connection, so the server log shows a `Connected` and `Client disconnected` pair from the kubelet every 10 seconds.

### Set up the cluster and the image

1. In Docker Desktop, enable Kubernetes (in its Kubernetes settings), then point `kubectl` at it and check:

   ```bash
   kubectl config use-context docker-desktop
   kubectl get nodes
   ```

   One node named `docker-desktop` means Docker Desktop is using its **kubeadm** cluster type. Several nodes mean the **kind** cluster type.

2. Build the image with the pinned tag:

   ```bash
   docker build -t gupnish/dnsd:2.0 .
   ```

3. Make the image visible to the cluster. This decides the `imagePullPolicy`:

   - **kubeadm:** the cluster shares Docker's local image store, so the build above is enough. `deployment.yaml` sets `imagePullPolicy: Never`, which tells Kubernetes to use that local image and never try to pull `gupnish/dnsd:2.0` from a registry (it was never pushed to one).
   - **kind:** each node is a container with its own image store and cannot see your local build, so the Pods would stay in `ErrImageNeverPull`. Push the image (`docker push gupnish/dnsd:2.0`, after `docker login`) and change `imagePullPolicy: Never` to `IfNotPresent` in `deployment.yaml`.

### Apply order

Redis is listed first in both files, so it is created first. The `dns` Pods also wait for Redis (up to 60 seconds, set by `REDIS_WAIT_SECONDS` in `deployment.yaml`, which leaves time to pull the Redis image on the first apply) and exit and restart if it never answers, so the order is not critical.

```bash
kubectl apply -f deployment.yaml -f service.yaml
kubectl wait --for=condition=available deployment/redis deployment/dns --timeout=90s
kubectl get pods -l 'app in (redis,dns)'
kubectl get svc
```

Both Pods should be `1/1 Running`, and the `dns` Service shows `5454:30054/TCP`. Quick check from the laptop, which should print an `ANSWER` line ending in `id=dns-...`:

```bash
python3 headless.py localhost 30054 "RESOLVE example.com A"
```

### Demo A: one replica, several simultaneous clients

With `replicas: 1` there is a single `dns` Pod, so every client must report the same id, and that id must equal the Pod name:

```bash
kubectl get pods -l app=dns
python3 headless.py localhost 30054 "REGISTER api.lab.local A 10.0.0.9 600"
for i in 1 2 3 4; do python3 headless.py localhost 30054 "RESOLVE api.lab.local A" | grep ANSWER & done; wait
```

The four `ANSWER` lines (they run at the same time) all end in the same `id=`, the Pod name from `kubectl get pods`. Several `python3 client.py localhost 30054` sessions open in different terminals at once work the same way.

### Demo B: three replicas

Scale the Deployment and wait until all three Pods are ready:

```bash
kubectl scale deploy/dns --replicas=3
kubectl rollout status deployment/dns --timeout=120s
kubectl get pods -l app=dns
```

Do not start the test until `kubectl get pods` shows all three Pods as `1/1` under READY. The readiness probe runs every 10 seconds, so a new Pod can take up to about 10 seconds to start receiving connections, and until then the connections all go to the Pods that are already ready.

Run the headless client ten times. Each run is one new connection, which the Service sends to one of the ready Pods:

```bash
python3 headless.py localhost 30054 "REGISTER web.lab.local A 10.0.0.5 600"
for i in $(seq 1 10); do python3 headless.py localhost 30054 "RESOLVE web.lab.local A"; done | grep ANSWER
```

Every line must show `10.0.0.5` (the record was stored by one Pod and is answered by the others), while the `id=` values should include at least two different Pod names. To count them:

```bash
for i in $(seq 1 10); do python3 headless.py localhost 30054 "RESOLVE web.lab.local A"; done | grep -o 'id=.*' | sort | uniq -c
```

Then delete one `dns` replica and check that the next client still works and still sees the record:

```bash
kubectl get pods -l app=dns
kubectl delete pod <one-dns-pod-name>
python3 headless.py localhost 30054 "RESOLVE web.lab.local A"
kubectl get pods -l app=dns
```

The Deployment starts a replacement Pod (with a new name), and the record is still there, because it lives in Redis and not in the deleted Pod. Do not delete the `redis` Pod during this demo: that empties the store (see below).

Two things that would make the demo look wrong when nothing is broken:

- **Do not use `kubectl port-forward` for demo B.** It connects to one single Pod and keeps using it, so every client would show the same id. The NodePort at `localhost:30054` spreads the connections.
- **Each connection stays on its Pod.** The Service balances per connection, not per command, so one interactive session always shows one id. Use separate headless runs to see the different ids.

**If the NodePort does not bind on `localhost` (it can fail on some Docker Desktop setups)**, use `kubectl port-forward` for demo A. The Service is still a NodePort. Keep this running in a second terminal and use port `5454` in place of `30054` in the demo A commands:

```bash
kubectl port-forward deploy/dns 5454:5454
python3 headless.py localhost 5454 "RESOLVE example.com A"
```

Port-forward stays on one Pod, which is fine for demo A (one replica). For demo B it would hide the load balancing, so run the clients inside the cluster, as in the next paragraph.

If `localhost:30054` is not reachable (this can happen with the kind cluster type), run the client inside the cluster instead, where the Service name `dns` is the host. This needs the image to be available to the cluster, as above:

```bash
for i in 1 2 3 4 5 6 7 8 9 10; do kubectl run client-$i --rm -i --restart=Never --image=gupnish/dnsd:2.0 --image-pull-policy=Never -- python headless.py dns 5454 "RESOLVE example.com A"; done 2>/dev/null | grep ANSWER
```

### If Redis restarts

The Redis Pod has no volume, so deleting or restarting it loses every record. The `dns` Pods keep running, answer `ERR backend unavailable` while Redis is down, and work again when it returns, but the zone records (`example.com` and the others) come back only when a server loads `zone.txt` at startup. After the Redis Pod has restarted, run:

```bash
kubectl rollout restart deployment/dns
```

### Troubleshooting

| What you see | Likely cause and fix |
|---|---|
| `dns` Pods in `ErrImageNeverPull` | The cluster cannot see the local image: the image was not built, or the cluster is the kind type (see "Set up the cluster and the image") |
| `dns` Pods in `CrashLoopBackOff` or `0/1` | `kubectl logs deploy/dns` shows why. `Could not reach Redis` means the `redis` Pod or Service is not up (`kubectl get pods,svc`) |
| `dns` Pods in `CrashLoopBackOff` with `Permission denied: '/app/server.py'` in `kubectl logs deploy/dns --previous` | The source files were built into the image with owner-only permissions. Check that the Dockerfile uses `COPY --chown=dnsuser:dnsuser`, run `chmod 644 *.py *.yaml *.txt Dockerfile`, rebuild the image, and run `kubectl rollout restart deployment/dns` (the tag is the same, so Kubernetes does not notice the new image by itself) |
| `dns` Pods in `CrashLoopBackOff` with `ValueError: invalid literal for int()` mentioning `REDIS_PORT` | Kubernetes injected its own `REDIS_PORT=tcp://...` variable. `enableServiceLinks: false` must be in the `dns` Pod spec in `deployment.yaml`; after adding it, `kubectl apply -f deployment.yaml` |
| `connection refused` on `localhost:30054` | The Pod is not ready yet (`kubectl get pods -l app=dns`), or use the in-cluster client above |
| Every client shows the same id with 3 replicas | You are connecting through `port-forward` or one long session, or the other Pods are not ready |

### Kubernetes demo

Screenshots are in [`demo/Phase-2-ss/`](demo/Phase-2-ss/):

| Screenshot | Shows |
|---|---|
| [`K8s-1-Setup.png`](demo/Phase-2-ss/K8s-1-Setup.png) | The Redis and `dns` Pods running (`1/1`) and the Services, with the `dns` NodePort `5454:30054/TCP` |
| [`K8s-2-Demo-A.png`](demo/Phase-2-ss/K8s-2-Demo-A.png) | Demo A: one replica, four simultaneous clients, every `ANSWER` ending in the same `id=` (the Pod name) |
| [`K8s-3-Demo-B-Three-Replicas.png`](demo/Phase-2-ss/K8s-3-Demo-B-Three-Replicas.png) | Demo B: three replicas `1/1`, ten clients, correct answers and at least two different ids |
| [`K8s-4-Delete-Pod.png`](demo/Phase-2-ss/K8s-4-Delete-Pod.png) | Deleting one `dns` Pod: the next client still works, the record is still there, and a replacement Pod appears |

### Clean up and package

```bash
kubectl delete -f service.yaml -f deployment.yaml
```

Before packaging, check that the files are readable by others, because `tar` keeps the permissions and whoever builds the image from your archive would otherwise hit the same `Permission denied`. The files should show `-rw-r--r--`:

```bash
ls -l ENPM631-DNS
chmod -R u+rwX,go+rX ENPM631-DNS
```

Package the submission (from the folder that contains the project folder):

```bash
COPYFILE_DISABLE=1 tar --exclude='.git' --exclude='.venv' --exclude='.DS_Store' --exclude='__pycache__' --exclude='claude.md' -czf ENPM631-week12.tar.gz ENPM631-DNS
```

## AI prompts

All AI prompts used during development are listed word for word, with notes on what I changed afterward, in [`PROMPTS.md`](PROMPTS.md).