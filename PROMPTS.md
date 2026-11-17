# AI Prompts Log

Every prompt sent to the AI assistant (Claude Code), verbatim and in order.
The note under each prompt says what I did with the answer or changed afterward.


### 1. 2026-11-17

> I have not started with anything, can you tell me what to do?

**What I changed afterward:**
Started writing the server.py file and tested it's connection. 

---

### 2. 2026-11-17

> First, let's set up a prompts file to log the prompts up.

**What I changed afterward:**

---

### 3. 2026-11-17

> can you check the current server file. I tested it and it is working fine with telnet connection and the response is good.

**What I changed afterward:**
Fixed the following problems as per the suggestion:
1. It's not reading lines (server.py:12). This is the important one. recv(4096) returns whatever bytes have arrived, which may be half a line or two lines. It looks like it works because telnet sends one whole line each time you press Enter, and an echo server doesn't care where the line breaks are. Once you start parsing REGISTER api.lab.local A 10.0.0.9, you need exactly one full command at a time. Look at client_socket.makefile(...) so you can read line by line.

2. Telnet sends \r\n, not just \n. When you parse commands, a stray \r will stick to the last word, so the TTL would be "30\r" and int() fails on it. Strip each line before splitting it.

3. It serves one client at a time (server.py:29). serve_client blocks the accept loop. Try it: open two telnet sessions, and the second one gets no echo until the first quits. Step 4 fixes this, but check it now so you see the problem with your own eyes.

4. One bad client can kill the server. If a client drops abruptly, recv can raise ConnectionResetError. Nothing catches it, so the whole server exits. The assignment says the server must never crash.

5. Minor: "Client disconnected" doesn't say which client. That will be confusing with several clients connected, so print the address.

---

### 4. 2026-11-17

> 

**What I changed afterward:**

---