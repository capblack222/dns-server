# ENPM631 – DNS Server over TCP
#### By Nishtha Gupta

A small DNS-style name server that runs over TCP and speaks a simple line-based text protocol. Clients can register records (A, AAAA, CNAME, TXT) with a TTL, and any other client can resolve them until the TTL expires.

This is a course project for ENPM631 (Advanced Networking). The server is stateless: records live in Redis, not in the server process, so any number of server replicas can answer any client. Every reply carries a server-id, so a client can see which replica answered. The code is Python, and the only third-party package is `redis-py`.

The final phase packages everything as a Helm chart: Redis, the server, a long-running client, and a HorizontalPodAutoscaler that adds server replicas when CPU rises and removes them when it falls. The load is simulated on the server side and switched on and off with `helm upgrade`. After the class presentation, a LoadBalancer Service was added so that clients outside the cluster have their own entry point (`localhost:2002` on Docker Desktop). See [Final phase: Helm chart and autoscaling](#final-phase-helm-chart-and-autoscaling).

## Quick start (final phase)

Docker Desktop with Kubernetes enabled, `helm`, and a working `kubectl top nodes` (metrics-server) are required. Full steps and expected output are in the final-phase section.

```bash
docker build -t gupnish/dnsd:3.0 .
helm install dnsd helm/dnsd
kubectl get pods,svc,hpa
kubectl logs -f -l app.kubernetes.io/component=client --prefix      # client-server conversation
python3 headless.py localhost 2002 "RESOLVE example.com A"           # laptop client through the LoadBalancer

# load on: the HPA scales the server up
helm upgrade dnsd helm/dnsd --reuse-values --set server.burnMs=50 --set client.replicas=3
kubectl get hpa dnsd-server -w

# load off: the HPA scales the server back to 1
helm upgrade dnsd helm/dnsd --reuse-values --set client.replicas=0

helm uninstall dnsd
```

The sections between here and the final-phase section (which is at the end of this README) describe the earlier weeks (local run, Docker and Compose, plain Kubernetes manifests) and are kept as they were.

## Files

```
.
├── server.py          # TCP server: one thread per client, records stored in Redis
├── client.py          # interactive client (REPL with line editing and history)
├── headless.py        # non-interactive client: host port "CMD1;CMD2;..." then exits
├── loop_client.py     # long-running client used by the chart's client Deployment
├── zone.txt           # permanent records loaded at server startup
├── requirements.txt   # pinned Python dependency (redis-py)
├── Dockerfile         # builds the image (gupnish/dnsd:3.0)
├── compose.yaml       # Redis + server + headless client on a user-defined network
├── k8s/               # Week 12 plain Kubernetes manifests
│   ├── deployment.yaml    # Redis and dns Deployments
│   └── service.yaml       # redis (ClusterIP) and dns (NodePort 30054) Services
├── helm/dnsd/         # final-phase Helm chart (see the final-phase section)
├── dnsd-0.2.1.tgz     # the packaged Helm chart
├── .dockerignore
├── .gitignore
├── demo/
│   ├── Phase-1-ss/    # screenshots of the shell and Compose demos
│   ├── Phase-2-ss/    # screenshots of the Week 12 Kubernetes demos
│   └── Phase-3-ss/    # screenshots of the final-phase Helm and HPA demos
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

> **Note (final phase):** the image is now `gupnish/dnsd:3.0` (it adds `loop_client.py`), and `compose.yaml` uses that tag. Replace `2.0` with `3.0` in the commands below.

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

> **Note (final phase):** `deployment.yaml` and `service.yaml` have moved into the `k8s/` folder (use `k8s/deployment.yaml` and `k8s/service.yaml` in the commands below), and they now use the image `gupnish/dnsd:3.0`. The final phase deploys with the Helm chart instead; see [Final phase: Helm chart and autoscaling](#final-phase-helm-chart-and-autoscaling).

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

## Final phase: Helm chart and autoscaling

The same DNS server, now deployed with one Helm chart. The server starts with one replica and a small CPU request and limit. When clients send commands while the simulated load is on, CPU rises above the target, and the HorizontalPodAutoscaler (HPA) adds server replicas. When the load stops, it removes them again. Because records live in Redis, every replica answers every client the same way.

### What changed since Week 12

| Change | Where |
|---|---|
| Simulated CPU load per command, switched by the `BURN_MS` environment variable (default 0 = off) | `server.py` |
| A long-running client that sends a command every second and reconnects every 30 seconds | `loop_client.py` (new) |
| The image includes `loop_client.py`; tag `gupnish/dnsd:3.0` | `Dockerfile`, `compose.yaml`, `k8s/deployment.yaml` |
| A Helm chart with Redis, server, client, Service and HPA | `helm/dnsd/` (new) |
| The Week 12 manifests moved | `k8s/deployment.yaml`, `k8s/service.yaml` |
| A LoadBalancer Service for clients outside the cluster, added after the presentation feedback (chart version 0.2.0) | `helm/dnsd/templates/service-lb.yaml` (new), `values.yaml` |

```
.
├── server.py  client.py  headless.py  loop_client.py  zone.txt  requirements.txt
├── Dockerfile  compose.yaml
├── k8s/                     # Week 12 plain manifests
│   ├── deployment.yaml
│   └── service.yaml
├── helm/dnsd/               # the Helm chart
│   ├── Chart.yaml           # chart dnsd 0.2.1, appVersion 3.0
│   ├── values.yaml          # every setting in one place
│   └── templates/
│       ├── _helpers.tpl     # name and label helpers
│       ├── redis.yaml       # Redis Deployment + ClusterIP Service
│       ├── server.yaml      # server Deployment
│       ├── service.yaml     # server NodePort Service (used inside the cluster)
│       ├── service-lb.yaml  # server LoadBalancer Service (for outside clients)
│       ├── client.yaml      # loop_client.py Deployment
│       ├── hpa.yaml         # HorizontalPodAutoscaler for the server
│       └── NOTES.txt        # printed after install and upgrade
├── dnsd-0.2.1.tgz           # packaged chart (helm package helm/dnsd)
└── demo/Phase-3-ss/         # final-phase screenshots
```

### Prerequisites

1. Docker Desktop with Kubernetes enabled, using the **kubeadm** cluster type (Settings → Kubernetes; newer Docker Desktop versions ask you to choose kubeadm or kind). The chart uses the locally built image and was tested only on kubeadm, where the LoadBalancer Service appears on `localhost`. Then point `kubectl` at it:

   ```bash
   kubectl config use-context docker-desktop
   kubectl get nodes
   ```

2. Helm 3 or later (`helm version`; built and tested with Helm 4.1.4).

3. **metrics-server.** The HPA reads Pod CPU from it, and Docker Desktop does not include it. Without it the HPA shows `<unknown>` and never scales. First check whether it is already installed:

   ```bash
   kubectl top nodes
   ```

   If that prints `error: Metrics API not available`, install the pinned release used for this project (v0.9.1). The patch adds `--kubelet-insecure-tls`, because Docker Desktop's kubelet uses a self-signed certificate that metrics-server would otherwise reject:

   ```bash
   kubectl apply -f https://github.com/kubernetes-sigs/metrics-server/releases/download/v0.9.1/components.yaml
   kubectl -n kube-system patch deployment metrics-server --type=json \
     -p '[{"op":"add","path":"/spec/template/spec/containers/0/args/-","value":"--kubelet-insecure-tls"}]'
   kubectl -n kube-system rollout status deployment/metrics-server --timeout=120s
   ```

   Wait about a minute for the first sample, then check that both of these print CPU and memory numbers:

   ```bash
   kubectl top nodes
   kubectl top pods -A
   ```

4. The Week 12 objects removed, because they use the same NodePort (30054):

   ```bash
   kubectl delete -f k8s/service.yaml -f k8s/deployment.yaml --ignore-not-found
   ```

   Port 2002 must also be free on the laptop, because Docker Desktop binds the LoadBalancer Service there (`lsof -nP -iTCP:2002 -sTCP:LISTEN` prints nothing). Otherwise pick another port with `--set server.loadBalancerPort=<port>`.

5. The image built on this machine. Docker Desktop's Kubernetes (kubeadm cluster type) shares Docker's image store, so the chart uses `imagePullPolicy: Never` and the image is never pushed:

   ```bash
   docker build -t gupnish/dnsd:3.0 .
   ```

### What the chart contains

| Template | Kubernetes object | Purpose |
|---|---|---|
| `redis.yaml` | Deployment + Service `dnsd-redis` (ClusterIP 6379) | Holds every record; reachable only inside the cluster |
| `server.yaml` | Deployment `dnsd-server` | The DNS server: CPU request 100m, limit 250m, readiness probe every 3 s |
| `service.yaml` | Service `dnsd-server` (NodePort 5454 → 30054) | Clients inside the cluster use the name `dnsd-server`; the laptop can also use `localhost:30054` |
| `service-lb.yaml` | Service `dnsd-server-lb` (LoadBalancer 2002 → 5454) | The entry point for clients outside the cluster; on Docker Desktop, `localhost:2002` |
| `client.yaml` | Deployment `dnsd-client` | Runs `loop_client.py`; its replica count is the load dial |
| `hpa.yaml` | HorizontalPodAutoscaler `dnsd-server` | Scales `dnsd-server` between 1 and 5 replicas at 50% average CPU |

**Names.** Helm builds every name from the release name: `<release>-redis`, `<release>-server`, `<release>-client`. This README always installs the release as `dnsd`, so the names above are fixed. The server's `REDIS_HOST` and the client's `LOOP_HOST` are built by the same template helper as the Service names, so they always match whatever the release is called.

**Labels.** Every Pod carries `app.kubernetes.io/instance=<release>` and `app.kubernetes.io/component=redis|server|client`. Both server Services select only `component=server`, so client connections never land on Redis or on a client Pod.

**Two Services, one set of Pods.** A Service is a stable address plus a label selector, and several Services can select the same Pods. `dnsd-server` is the internal entry point used by the client Deployment. `dnsd-server-lb` is the external one, for clients outside the cluster. Both use the same selector, so they reach the same server Pods, and because every record lives in Redis, a client gets the same answer whichever Service it came through. The LoadBalancer listens on port 2002 and forwards to the container's port 5454 (`targetPort`), so the server code did not change. On a cloud cluster, the provider would give it a public `EXTERNAL-IP`. On Docker Desktop, `EXTERNAL-IP` is `localhost` and the port is bound on the laptop. The three Service types build on each other (ClusterIP, then NodePort adds a node port, then LoadBalancer adds an external address), so `kubectl get svc` also shows an automatically assigned node port for `dnsd-server-lb`.

**Service links.** Every Pod sets `enableServiceLinks: false`, so Kubernetes does not inject variables such as `<SERVICE>_PORT=tcp://...` that could collide with the program's own settings (the Week 12 `REDIS_PORT` crash).

### Settings (`values.yaml`)

| Key | Default | What it controls |
|---|---|---|
| `image.repository` / `image.tag` | `gupnish/dnsd` / `"3.0"` | The image for the server and client |
| `image.pullPolicy` | `Never` | Use the locally built image |
| `redis.image` | `redis:7.4` | The Redis image |
| `server.burnMs` | `0` | CPU milliseconds burned per command (0 = no load) |
| `server.resources` | request 100m CPU / 64Mi, limit 250m CPU / 128Mi | The HPA measures CPU against the request |
| `server.nodePort` | `30054` | The NodePort on the laptop |
| `server.loadBalancerPort` | `2002` | The LoadBalancer Service's port (falls back to 2002 if set empty) |
| `server.readinessPeriodSeconds` | `3` | How often Kubernetes checks that a server Pod is ready |
| `client.replicas` | `1` | Number of looping clients (1 calm, 3 for load, 0 to stop) |
| `client.command` | `RESOLVE example.com A` | The command each client repeats |
| `client.intervalSeconds` / `client.reconnectSeconds` | `1` / `30` | Seconds between commands / seconds per connection |
| `hpa.enabled` | `true` | When false, `server.replicas` sets a fixed count |
| `hpa.minReplicas` / `hpa.maxReplicas` | `1` / `5` | The HPA's range |
| `hpa.targetCPUUtilizationPercentage` | `50` | Target average CPU, as a percentage of the request |
| `hpa.scaleDownStabilizationSeconds` | `60` | How long CPU must stay low before replicas are removed (Kubernetes default: 300) |

Any of these can be changed at install or upgrade time with `--set key=value`.

### How the load works

The load is generated **on the server side**. The protocol is unchanged: there is no special load command.

- **`BURN_MS`.** The server reads this environment variable once at startup and prints it (`Burn per command: 50 ms`). Before answering each command, it busy-loops until it has used that many milliseconds of CPU. With 0 (the default) it does nothing.
- **Bad values cannot crash the server.** A non-numeric or negative value prints a warning (`WARNING: BURN_MS='abc' is not a number, using 0`) and the server runs with no burn, so a typo in `--set` during the demo is harmless.
- **CPU time, not wall-clock time.** The loop measures `time.thread_time()`, the CPU time used by this thread only. It stops counting while the Pod is throttled at its 250m limit or the thread waits for Python's GIL, so `BURN_MS=50` really costs 50 ms of CPU per command. A wall-clock timer (`time.monotonic()`) would count paused time too, so a throttled Pod would use less CPU than intended and the HPA would see less load than planned. A `time.sleep()` would use no CPU at all.
- **The readiness probe never burns.** The probe opens a TCP connection and closes it without sending a command. The burn runs inside `handle_command`, which runs only when a command arrives, so idle Pods stay idle.
- **Switching it on and off.** `helm upgrade --set server.burnMs=50` changes the server Pod's environment, so Kubernetes replaces the server Pods with new ones that start with the new value. The replica count is not part of the chart while the HPA is on, so the upgrade does not reset what the HPA chose.

### The looping client

`loop_client.py` runs in the `dnsd-client` Deployment and never exits by itself. Its settings are environment variables, which the chart fills from `client.*`:

| Variable | Default | Meaning |
|---|---|---|
| `LOOP_HOST` | `localhost` (chart: `dnsd-server`) | The server's host name |
| `LOOP_PORT` | `5454` | The server's port |
| `LOOP_COMMAND` | `RESOLVE example.com A` | A command with a one-line reply |
| `LOOP_INTERVAL` | `1` | Seconds between commands |
| `LOOP_RECONNECT` | `30` | Seconds before it opens a new connection |

- Every reply is printed with a timestamp, and the reply ends with the id of the Pod that answered, so `kubectl logs` shows the conversation.
- **Why it reconnects.** The Service balances connections, not commands. A client that kept one connection forever would stay on the first server Pod, and Pods added by the HPA would get no load. Reconnecting every 30 seconds spreads the clients over all ready Pods.
- **It survives server failures.** A refused, reset or timed-out connection (5 s timeout), or the server closing the connection, prints one line and retries after 1 second. This covers scale-down, `helm upgrade` replacing the server Pods, and a deleted Pod.
- **It stops at once on SIGTERM.** As PID 1 in a container, Python ignores SIGTERM by default, so without a handler `--set client.replicas=0` would leave the clients sending load for the 30-second grace period.
- The names start with `LOOP_` rather than `DNS_`, so they can never collide with variables Kubernetes injects for a Service.

### How the HPA decides

Every 15 seconds the HPA reads the server Pods' CPU from metrics-server and computes:

```
utilization      = average CPU used per Pod / CPU request (100m)
desired replicas = ceil(current replicas × utilization / target (50%))
```

The target of 50% of a 100m request means about **50m of CPU per Pod**. The demo load is 3 clients × 1 command per second × 50 ms of CPU = **150m** in total, so the HPA should settle near `ceil(150m / 50m)` = **3 replicas**, below the maximum of 5. Scale-up happens as soon as the average is above the target. Scale-down waits until CPU has stayed low for 60 seconds (`hpa.scaleDownStabilizationSeconds`), so the count does not jump up and down.

### Demo

Use four terminals: one for commands, one for `kubectl get hpa dnsd-server -w`, one for `kubectl get pods -l app.kubernetes.io/component=server -w`, and one for the client logs.

#### 1. Install (no load)

```bash
helm lint helm/dnsd
helm install dnsd helm/dnsd
kubectl get pods,svc,hpa
```

All three Pods (`dnsd-redis`, `dnsd-server`, `dnsd-client`) should be `1/1 Running`, the `dnsd-server` Service should show `5454:30054/TCP`, the `dnsd-server-lb` Service should show `LoadBalancer` with `EXTERNAL-IP` `localhost` and `2002:<node port>/TCP`, and the HPA should show `1` replica. The HPA's CPU column can read `<unknown>` for the first minute while metrics-server collects its first sample.

#### 2. The application running and talking

```bash
kubectl logs -l app.kubernetes.io/component=server --prefix --tail=-1 | head
kubectl logs -f -l app.kubernetes.io/component=client --prefix
python3 headless.py localhost 30054 "RESOLVE example.com A"
```

The server log starts with `Server id: dnsd-server-...`, `Burn per command: 0 ms (off)` and the zone load. The client log shows one line per second, such as `RESOLVE example.com A -> ANSWER example.com A 192.0.2.10 ttl=never id=dnsd-server-...`. The laptop client gets the same answer through the NodePort. `kubectl get hpa` shows low CPU (a few percent of the 50% target) and 1 replica.

#### 3. Load on: scale up

```bash
helm upgrade dnsd helm/dnsd --reuse-values --set server.burnMs=50 --set client.replicas=3
kubectl get hpa dnsd-server -w
kubectl top pods -l app.kubernetes.io/component=server
```

The upgrade replaces the server Pod (the replica count stays 1), and the clients print a short `Connection problem ... retrying` while that happens. The new Pod logs `Burn per command: 50 ms`. Within about a minute the HPA's CPU column climbs above 50%, and its replica count rises toward 3. In the client logs, the `id=` values change as clients reconnect to the new Pods.

#### 4. Statelessness: several servers share one store

While three server Pods are running, register a record through one connection and resolve it through many new connections:

```bash
python3 headless.py localhost 30054 "REGISTER demo.lab.local A 10.0.0.5 600"
for i in $(seq 1 6); do python3 headless.py localhost 30054 "RESOLVE demo.lab.local A"; done | grep ANSWER
```

Every line shows `10.0.0.5`, while the `id=` values name different Pods: the record was written by one Pod and is answered by the others, because it lives in Redis. Then delete one server Pod and resolve again:

```bash
kubectl get pods -l app.kubernetes.io/component=server
kubectl delete pod <one-dnsd-server-pod>
python3 headless.py localhost 30054 "RESOLVE demo.lab.local A"
```

The record is still there, and the Deployment starts a replacement Pod. No Pod held anything another Pod needs. The Service uses `sessionAffinity: None`, because no client has to return to the same Pod.

#### 5. Load off: scale down

```bash
helm upgrade dnsd helm/dnsd --reuse-values --set client.replicas=0
kubectl get hpa dnsd-server -w
```

The clients stop at once, and the server Pods are not restarted, because only the client Deployment changed. CPU falls to near 0%, and after 60 seconds of low CPU the HPA reduces the server to 1 replica. Connections still open on a removed Pod are dropped; the looping client would reconnect by itself.

To return to the calm state with one client and no burn (this restarts the server Pod):

```bash
helm upgrade dnsd helm/dnsd --reuse-values --set server.burnMs=0 --set client.replicas=1
```

#### 6. External clients through the LoadBalancer

To show different Pods answering, raise the HPA's minimum to 3. This changes no environment variable, so the server Pods are not restarted, and no load is needed:

```bash
helm upgrade dnsd helm/dnsd --reuse-values --set hpa.minReplicas=3
kubectl rollout status deployment/dnsd-server --timeout=120s
kubectl get pods,svc,hpa
```

Three server Pods are `1/1`, and the HPA shows `MINPODS 3` with 3 replicas at low CPU. The Services list shows both server Services: `dnsd-server` (NodePort `5454:30054/TCP`) and `dnsd-server-lb` (LoadBalancer, `EXTERNAL-IP` `localhost`, `2002:<node port>/TCP`). Then use the LoadBalancer from the laptop:

```bash
python3 headless.py localhost 2002 "REGISTER lb.lab.local A 10.0.0.7 600"
for i in $(seq 1 6); do python3 headless.py localhost 2002 "RESOLVE lb.lab.local A"; done | grep ANSWER
python3 headless.py localhost 30054 "RESOLVE lb.lab.local A"
```

Every line shows `10.0.0.7`, with at least two different `id=` values, because each headless run opens a new connection. The last line asks through the NodePort Service and gets the same answer: both Services lead to the same Pods and the same Redis. Return to one replica afterwards:

```bash
helm upgrade dnsd helm/dnsd --reuse-values --set hpa.minReplicas=1
```

#### 7. History and clean up

```bash
helm history dnsd
helm uninstall dnsd
```

`helm history` lists every revision (install, load on, load off, and the LoadBalancer step) with its status. `helm uninstall` removes every object the chart created.

### Final-phase demo screenshots

Screenshots are in [`demo/Phase-3-ss/`](demo/Phase-3-ss/):

| Screenshot | Shows |
|---|---|
| [`Helm-1a-Install.png`](demo/Phase-3-ss/Helm-1a-Install.png) | `helm lint` (0 charts failed) and `helm install dnsd helm/dnsd` (revision 1) with the NOTES output |
| [`Helm-1b-Objects.png`](demo/Phase-3-ss/Helm-1b-Objects.png) | `kubectl get pods,svc,hpa` right after the install: the Redis, server and client Pods `1/1 Running`, Service `dnsd-server` as NodePort `5454:30054/TCP`, and the HPA at 1 replica (CPU still `<unknown>` before the first metrics sample) |
| [`Helm-2a-Logs.png`](demo/Phase-3-ss/Helm-2a-Logs.png) | Server log with connections arriving, and the client log: one `RESOLVE example.com A` per second, each `ANSWER` ending in `id=dnsd-server-...` |
| [`Helm-2b-Laptop-Client.png`](demo/Phase-3-ss/Helm-2b-Laptop-Client.png) | The laptop client resolving `example.com` through the NodePort (`localhost:30054`), answered by the same server Pod |
| [`Helm-3-HPA-Idle.png`](demo/Phase-3-ss/Helm-3-HPA-Idle.png) | No load: the HPA at `cpu: 2%/50%` with 1 replica, and `kubectl top pods` showing a few millicores per Pod |
| [`Helm-4-Load-On.png`](demo/Phase-3-ss/Helm-4-Load-On.png) | Load on with `helm upgrade --reuse-values --set server.burnMs=50 --set client.replicas=3` (NOTES: `Burn per command: 50 ms, clients: 3`), then `kubectl get hpa -w`: CPU 2% → 134%, and the HPA scales the server from 1 to 3 replicas, settling at 44% |
| [`Helm-5-Scaled-Pods.png`](demo/Phase-3-ss/Helm-5-Scaled-Pods.png) | Three server Pods `1/1` and `kubectl top pods`: the CPU is uneven between them, because each client stays on one Pod until it reconnects |
| [`Helm-6-Stateless.png`](demo/Phase-3-ss/Helm-6-Stateless.png) | Three clients answered by three different server Pods (`id=` values `...7fqxp`, `...8zk9p`, `...bwsz2`), all with the same answer |
| [`Helm-7-Delete-Pod.png`](demo/Phase-3-ss/Helm-7-Delete-Pod.png) | One server Pod deleted while the clients run; the Deployment starts a replacement (5 s old), and the other Pods keep serving |
| [`Helm-8-Load-Off.png`](demo/Phase-3-ss/Helm-8-Load-Off.png) | Load off with `helm upgrade --reuse-values --set client.replicas=0` (NOTES: `Burn per command: 50 ms, clients: 0`), then `kubectl get hpa -w`: CPU falls to 1%, and after the 60 s stabilization window the HPA scales from 3 replicas to 1 |
| [`Helm-9-History.png`](demo/Phase-3-ss/Helm-9-History.png) | `helm history dnsd`: revision 1 (install), 2 (load on) and 3 (load off) |

| [`Helm-10a-LB-Service.png`](demo/Phase-3-ss/Helm-10a-LB-Service.png) | After `hpa.minReplicas=3`: `kubectl rollout status` (rolled out), then `kubectl get pods,svc,hpa`: three server Pods `1/1`, `dnsd-server` as NodePort `5454:30054/TCP`, `dnsd-server-lb` as LoadBalancer with `EXTERNAL-IP` `localhost` and `2002:32017/TCP`, and the HPA at `cpu: 1%/50%`, `MINPODS 3`, 3 replicas |
| [`Helm-10b-LB-Clients.png`](demo/Phase-3-ss/Helm-10b-LB-Clients.png) | Laptop clients through `localhost:2002`: the `REGISTER` is answered by `...mzzb7`, then six `RESOLVE` calls all return `10.0.0.7` from all three server Pods (`...v84th`, `...bj568`, `...mzzb7`), and the same answer comes through the NodePort `localhost:30054` |

Shots 4 and 8 come from a second full run of the same steps (install, load on, load off), because the first run's load-off upgrade was missing `--reuse-values`. The other shots come from the first run, so the Pod names differ between them.

### Considered alternative: a client-triggered BURN command

I first designed the load as a new protocol command, `BURN <ms>`, sent by a separate load-client Deployment. It had advantages: the load starts and stops without restarting any server Pod, and the readiness probe can never trigger it. I did not use it, because the professor asked for the load to be generated on the server side and `helm upgrade --set` was the method taught in class. The server-side setting also keeps the DNS protocol unchanged.

### Final-phase limitations

- Redis is a single instance with no persistence, and the HPA does not scale it. Restarting Redis empties the store, and the zone records return only when a server Pod starts (`kubectl rollout restart deployment/dnsd-server`).
- The burn is simulated load, not real DNS work, and it makes every reply slower by at least `BURN_MS`, more when the Pod is throttled at its CPU limit.
- Connections stay on one Pod. Balancing happens only when clients reconnect, so new Pods take up to `client.reconnectSeconds` to receive load.
- Scale-down drops the open connections on the removed Pods. The server exits at once on SIGTERM and does not drain them.
- Changing `server.burnMs` restarts the server Pods. Do not mix `kubectl scale` with `helm upgrade`: the HPA owns the server's replica count.
- The LoadBalancer Service is always created; there is no value to switch it off. On Docker Desktop it binds `localhost:2002` on the laptop. On a cluster with no load-balancer provider (bare kubeadm, kind, minikube without `minikube tunnel`), its `EXTERNAL-IP` stays `<pending>`, and the NodePort or the internal Service still work.
- The chart expects the image in Docker Desktop's local image store (`imagePullPolicy: Never`). On a cluster that cannot see local images (such as the kind cluster type), push the image and set `--set image.pullPolicy=IfNotPresent`.

### Final-phase troubleshooting

| What you see | Likely cause and fix |
|---|---|
| HPA shows `<unknown>/50%` | metrics-server is missing or has no sample yet (wait a minute and check `kubectl top pods`), or the server Pods have no CPU request |
| `helm install` fails: port 30054 already allocated | The Week 12 `dns` Service is still running: `kubectl delete -f k8s/service.yaml -f k8s/deployment.yaml` |
| Pods in `ErrImageNeverPull` | The image `gupnish/dnsd:3.0` was not built on this machine, or the cluster cannot see local images |
| Server Pod in `CrashLoopBackOff` with `Could not reach Redis` | The Redis Pod is not ready yet (`kubectl get pods`); the server waits 60 s, then restarts |
| Load is on but replicas stay at 1 | The server log does not show `Burn per command: 50 ms` (check for a `WARNING`), or `client.replicas` is 0 |
| Replicas go straight to 5 | The load is too high for the 250m limit: lower `server.burnMs` or `client.replicas` |
| `dnsd-server-lb` shows `EXTERNAL-IP <pending>` | The cluster has no load-balancer provider (see the limitations); use `localhost:30054` instead |
| `connection refused` on `localhost:2002` | Another program holds port 2002 on the laptop (`lsof -nP -iTCP:2002 -sTCP:LISTEN`): stop it, or `helm upgrade dnsd helm/dnsd --reuse-values --set server.loadBalancerPort=<free port>` |
| Client logs show `NXDOMAIN` for `example.com` | Redis restarted and lost the zone records: `kubectl rollout restart deployment/dnsd-server` |

### Package and submit

Package the chart (this creates `dnsd-0.2.1.tgz`, which can be installed directly with `helm install dnsd dnsd-0.2.1.tgz`):

```bash
helm lint helm/dnsd
helm package helm/dnsd
```

Check that no `latest` tag is used anywhere, and that the files are readable by others (`tar` keeps permissions):

```bash
grep -rn "latest" --include='*.yaml' --include='Dockerfile' --include='*.tpl' .
chmod -R u+rwX,go+rX .
```

Create the tarball from the folder that contains the project folder:

```bash
COPYFILE_DISABLE=1 tar --exclude='.git' --exclude='.venv' --exclude='.DS_Store' --exclude='__pycache__' --exclude='claude.md' -czf ENPM631-final.tar.gz ENPM631-DNS
```

## AI prompts

All AI prompts used during development are listed word for word, with notes on what I changed afterward, in [`PROMPTS.md`](PROMPTS.md).