# FallAlert

Turns a phone into a fall detector that runs in the browser. When the phone feels a hard impact followed by stillness, it asks "Are you okay?". If nobody answers in 15 seconds, every connected receiver rings and gets the time and the GPS position.

Built for Computer Networks and Distributed Systems at San Diego State University, Fall 2026.

![Sender question, receiver alarm and delivery confirmation](docs/screenshots.png)

## The networking problem

An alert crosses two TCP connections: sender to server, and server to receiver. TCP only guarantees delivery inside each one, so `send()` can succeed on the first while nobody gets the alert on the second.

FallAlert adds its own confirmation on top of WebSocket:

- Each receiver answers every `crash_alert` with an `ack`, and the server forwards it only to the sender that created the alert.
- If no `ack` arrives in 3 seconds, the sender sends the same alert again, up to 3 retries.
- Every alert has an `event_id`. A receiver that gets it twice rings once but confirms both times.
- If the sender is offline, it keeps the alert and sends it when the connection comes back.
- After 10 seconds without confirmation, the sender's screen says that nobody has confirmed yet.

All the messages are described in [PROTOCOL.txt](PROTOCOL.txt).

## How to run it

You need Python 3.9 or later.

```
pip install -r requirements.txt
python server.py
```

The server listens on port 8080 and opens a public HTTPS link, because iPhones only allow the motion sensor on HTTPS pages. The links are printed in the terminal and saved in `links.txt`.

1. Open `/receiver` on one phone and tap **Enable alarm sound**.
2. Open `/sender` on another and tap **Start fall detection**.
3. Tap **Simulate fall** to test it without dropping the phone.

The link uses ngrok if there is a token in `NGROK_AUTHTOKEN` or in the ngrok config, and a Cloudflare quick tunnel if not. On Windows the program is downloaded the first time. On macOS and Linux, install `ngrok` or `cloudflared` first. Without a tunnel, the server prints a local Wi-Fi address.

## How a fall is detected

| Case | Rule |
| --- | --- |
| Fall | A reading above 25 m/s², then 2.5 s in which the acceleration changes by less than 2 m/s² |
| Violent shaking | 12 or more peaks above 30 m/s² within 3 s, spread over at least 2 s |

A phone at rest reads about 9.8 m/s². The 1.5 s after an impact are ignored, so bounces do not count as movement.

## Files

```
server.py             WebSocket relay and web server (aiohttp)
tunnel.py             Public HTTPS link with ngrok or Cloudflare
PROTOCOL.txt          Message format
public/sender.html    Phone that may fall: detection, question, alert and retries
public/receiver.html  Phone that gets the alarm: live chart, alarm and map links
public/style.css      Shared styles
```

## Limitations

- This is a class project, not a medical or safety device.
- The page must stay open with the screen on.
- There is no login. Anyone with the link can open the receiver page and see alerts with their GPS position, so share it only with people you trust and stop the server when you finish.
- The server keeps everything in memory, so a restart forgets who created each alert.
