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
Claude created a Prompt file and automatically added the previous prompts to it.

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

> When I try running '
> REGISTER api.lab.local A 10.0.0.9 30
> OK
> RESOLVE api.lab.local A
> NXDOMAIN
> ' it keeps returning me NXDOMAIN, as in not found. What is the issue behind it? 

**What I changed afterward:**
Claude diagnosed likely causes:

1. Hidden characters from telnet. If you fix a typo with Backspace or use the arrow keys in telnet, the terminal shows clean text, but telnet sends the raw keystroke bytes too (\x7f, ^H, \x1b[D). The server then stores a name like api.lab.loca\x7fl. REGISTER says OK, and your later RESOLVE asks for a different name, so you get NXDOMAIN.
2. The server restarted between the two commands. Records live only in memory, so a restart (or running an older copy of the file) wipes them.
3. More than 30 seconds passed. With ttl 30, the record expires and NXDOMAIN is the correct answer.

And the issue turned out to be from first, so I handled that on server side.

---
### 5. 2026-11-18

> Check the server script again and see if there is anything left to implement before starting the client script.

**What I changed afterward:**
- Added a check for record types.
- Added zone.txt file to preload records at startup.
- Fix for bogus characters being returned to server.
- QUIT command to close the connection.


---

### 6. 2026-11-18

> Check the client script and see if there is anything missing. Also, check if the issue of extra characters is being handled. 

**What I changed afterward:**
Fixed and added the following:
- A >  prompt and a one-line "Connected to host:port" message.
- Ctrl+C exit is clean.
- If the server hangs, the client doesn't wait forever. A timeout has been added.
- The client use the reply to decide when it's done, and when to exit. It no longer assumes that the server will always send "END" at the end of a multi-line reply. It also exits on BYE or GOODBYE, and prints any error messages from the server.
- Arrow keys and backspace are handled correctly, so the server doesn't see any extra characters.

---

### 7. 2026-11-18

> 3. A record named ERR breaks LIST, and every reply after it goes out of sync (client.py:78). This one is subtle. After REGISTER ERR A 1.1.1.1, this happened:
> ```
> > LIST
> ...
> ERR A 1.1.1.1 ttl=60          ← the record line starts with "ERR ", so the client stops reading here
> > RESOLVE dns.google A
> END                           ← the leftover from LIST
> > QUIT
> ANSWER dns.google A 8.8.8.8   ← the answer to RESOLVE
> ```
> From that point on, every command shows the previous command's reply. The rule "stop on any line starting with ERR " is too broad. Think about where in a reply an ERR can actually appear. Could it be the 5th line of a successful LIST?
>
> help me understand this.

**What I changed afterward:**
To fix this after understanding the issue, I added the rule that an ERR line during LIST is an error only if it has no " ttl=" in it.

---

### 8. 2026-11-18

> Check the headless script now. 

**What I changed afterward:**
The headless script is working fine. It is able to send commands to the server and get the response. But, claude showed me a few bugs in the script and I fixed them. The bugs were:
- The script was not handling the case when the server sends an error message. I added a check for this and print the error message to the console.
- The script was not handling the case when the server sends a multi-line response. I added a check for this and print the response to the console.
- The script was not handling the case when the server sends a BYE message. I added a check for this and exit the script with status 0.

---

### 9. 2026-11-18

> Before we start with Docker files, can you check the gitignore file and if it is proper. 

**What I changed afterward:**
Added a few more files to the gitignore file. 

---

### 10. 2026-11-18

> Write the Readme file for what has been completed till now. 

**What I changed afterward:**
Claude wrote a Readme file for the project. I made a few changes to it and added some more information about the project. 

---

### 11. 2026-11-18 

> Give me the steps to follow for the demo. I am planning to take screenshots.

**What I changed afterward:**
I followed the steps given by Claude and took screenshots of the demo. I also added a few more steps to the demo to show the functionality of the project.

---

### 12. 2026-11-18 

> Write the docker related files for me.

**What I changed afterward:**
Claude wrote the docker related files for me. I made a few changes to it and added some more information about the project.

---

### 13. 2026-11-18 

> Why does the Compose client use dns-server instead of localhost, and what does depends_on actually guarantee?

**What I changed afterward:**
Nothing, I just wanted to understand the reason behind it.

---

### 14. 2026-11-18 

> Give me the steps for running the docker demo.

**What I changed afterward:**
I followed the steps given by Claude for docker container demo and added a few more steps to it to show the functionality of the project. And attached the screenshots of the demo to the Readme file.

---

### 15. 2026-11-18 

> Review my finished README against the assignment checklist and tell me what’s missing.

**What I changed afterward:**
I added the missing points to the Readme file and made a few changes to it. 

---

### 16. 2026-11-18

> Check the current status of this project as final submission.

**What I changed afterward:**
Claude said that the project is complete and ready for submission. No changes were made to the project after this prompt.

---

### 17. 2026-11-28

> Can you explain what needs to be done and the steps I need to follow?
> 
> [Pasted the Week 12 assignment text: same theme as Week 11, make the server a
> stateless Kubernetes Service with a server-id in every reply, headless client,
> Dockerfile, deployment.yaml, service.yaml, demo parts A and B, and the grading
> breakdown. Full text omitted here for length.]

**What I changed afterward:**
Based on the steps provided by Claude, I plan to modify the DNS server to support unique server IDs and use Redis for record storage with TTL-based expiration. I will update both clients to handle server responses, rebuild the Docker image as `gupnish/dnsd:2.0`, and configure Kubernetes Deployments and NodePort Services for DNS and Redis. I will then test both scenarios (single Pod and three replicas), verify registration and resolution behavior, capture screenshots, document the implementation in a README, and package the project into a tar archive.

---

### 18. 2026-11-28

> Which parts of server.py keep state inside the process?

**What I changed afterward:**
The parts of server.py that keep state inside the process are the in-memory data structures used to store DNS records and their associated metadata.
---

### 19. 2026-11-28

> So i think before starting with updating the server file, I should create the Redis store to keep the pairings there to be retrieved. Do you think tht is a smart move to start with? If so, then what should be the structure of the redis store because we need the TTL too with key value pair. 

**What I changed afterward:**
Started working on the Redis store and created a structure for it. The structure is as follows:
- Key: "record:<name>:<type>" (e.g., "record:api.lab.local:A")
- Value: "<value>:<ttl>" (e.g., "10.0.0.1:3600")

---

### 20. 2026-11-30

> Can you check the redis implementation and the changes wrt that? Is the app stateless now?

**What I changed afterward:**
The Redis implementation is complete and the app is now stateless. All DNS records are stored in Redis with their respective TTLs, and the server no longer maintains any in-memory state. But the following issues were found:
- Zone record preloading is misbehaving. The records are getting loaded but all have an expiry of 1 hour. I need to fix this to load the records with their no expiration TTL at all.
- Preloading error is throwing the same backend not available error. This needs to be separated.
- DELETE command is not currently checking for the record type, so it will delete any record with the same name regardless of type. This needs to be fixed to check for both name and type before deleting.

---

### 21. 2026-12-01

> zone records shouldn't expire, check my fixes now.

**What I changed afterward:**
The zone records are now being loaded with no expiration TTL, and the preloading error has been separated from the backend not available error. Fixes still remaining:
- The DELETE command fix to check for both name and type before deleting a record. 
- Permanent records are being overwritten by new records with the same name and type. I am planning to add a check to prevent overwriting permanent records with new records of the same name and type by going with the suggestion of Claude to make zone records read-only. I will implement this by adding a check in the REGISTER command to see if the record being registered is a zone record, and if so, return an error message indicating that zone records cannot be overwritten.

---

### 22. 2026-12-01

> Can you review the changes and see if updates are in place and I am good to proceed to K8? log it

**What I changed afterward:**
I got the go ahead from Claude to proceed with the K8 implementation. The Redis store is now properly handling TTLs, zone records are read-only, and the DELETE command checks for both name and type before deleting a record. The server is now stateless and ready for deployment in Kubernetes.

---

### 23. 2026-12-02

> Log it. I am getting the following error:
>
> ```
> Found 2 pods, using pod/dns-74947f77b6-2s2rd
> Traceback (most recent call last):
>   File "/app/server.py", line 24, in <module>
>     REDIS_PORT = int(os.environ.get("REDIS_PORT", 6379))
>                  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
> ValueError: invalid literal for int() with base 10: 'tcp://10.104.82.185:6379'
> ```

**What I changed afterward:**
The issue was that the REDIS_PORT environment variable was being set to the full Redis URL instead of just the port number. I fixed this by selecting the fix suggested by Claude to turn the feature 'enableServiceLinks' off in the deployment.yaml file. This prevents Kubernetes from automatically injecting the full Redis URL into the environment variable, allowing the server to correctly parse the port number. I selected this fix because it is the simplest and most straightforward solution to the problem, and it does not require any changes to the server code or the way the Redis service is configured. After making this change, I redeployed the application and verified that the server was able to connect to Redis without any errors.

---

### 24. 2026-12-02

> I added enableServiceLinks false, check my fix. Smoke test worked on my end! Log it

**What I changed afterward:**
The smoke test worked fine, no further pressing issues were found and readme was in place. So, I am starting with the demo part and capturing the screenshots. 

---

### 25. 2026-12-02

> Check the readme and see if everything is included and in place. log it

**What I changed afterward:**
Readme is in place and only minor cosmetic fixes were needed. I am now going to create a tar file of the project and submit it.
