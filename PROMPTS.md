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
I followed the steps given by Claude for docker conatainer demo and added a few more steps to it to show the functionality of the project. And attached the screenshots of the demo to the Readme file.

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
