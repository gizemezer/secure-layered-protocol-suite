# secure-layered-protocol-suite

A custom layered network protocol stack with stop-and-wait reliability, AES/XOR security modes, and HTTPS-based traffic obfuscation.

This project implements a strict separation of concerns across three layers — application, transport, and carrier — and a client/server messaging app that runs on top of them in four selectable modes: `default`, `secure`, `obfs`, and `secure_obfs`.

```
Application UI (Client / Server)
        ↓
Custom Application-Layer Protocol   (ApplicationProtocol.py)
        ↓
Custom Transport-Layer Protocol     (TransportProtocol.py, TransportProtocolApi.py)
        ↓
Carrier Layer
   ├── UDP socket            (default / secure modes)
   └── HTTPS (Flask, TLS)    (obfs / secure_obfs modes)   (HttpsCarrier.py)
```

The application layer never touches raw sockets — it only calls `tp_send()` / `tp_recv()` exposed by the transport layer. All HTTPS and socket logic lives exclusively in the carrier layer.

---

## Features

### Transport Layer
- **20-byte custom header**: protocol version, flags (`DATA`, `ACK`, `SYN`, `FIN`), sequence number, ack number, payload length, CRC32 checksum, window size, timestamp, message ID — packed/unpacked manually byte-by-byte to avoid platform alignment issues.
- **Stop-and-Wait ARQ**: every packet is sent and the sender blocks until the matching ACK arrives or the timeout/retry budget is exhausted.
- **Per-client sequence tracking**: the server tracks an independent expected sequence number per client address, so multiple clients can talk to one server without their sequence numbers colliding.
- **CRC32 error detection**: every packet's checksum is verified on receipt; corrupted packets are silently dropped (triggering retransmission via the ARQ timeout).
- **Duplicate/out-of-order handling**: packets with an unexpected sequence number are not delivered to the application layer; the last valid ACK is re-sent instead.
- **Simulated packet loss**: a configurable `loss_rate` lets you test retransmission behavior without a real lossy network.

### Application Layer
- **Message types**: `HELLO`, `MODE_SELECT`, `MSG`, `ACK_MSG`, `ERROR`, `FIN`.
- **JSON message body**, serialized to bytes before entering the security pipeline.
- **Four operation modes**, each defining a different processing pipeline before the data reaches the transport layer:

| Mode | Pipeline |
|---|---|
| `default` | JSON → Base64 → Transport |
| `secure` | JSON → AES (Fernet) → Base64 → Transport |
| `obfs` | JSON → Base64 → Transport over HTTPS |
| `secure_obfs` | JSON → XOR → AES (Fernet) → Base64 → Transport over HTTPS |

- **Symmetric encryption** via `cryptography.fernet.Fernet` (AES under the hood) with a pre-shared key.
- **XOR obfuscation layer** (key-based byte XOR, symmetric by construction) as an additional optional step.

### Carrier Layer
- **UDP carrier** for `default` and `secure` modes — a plain `socket.SOCK_DGRAM` socket.
- **HTTPS carrier** for `obfs` and `secure_obfs` modes — a Flask server with self-signed (adhoc) TLS certificates, exposing:
  - `POST /api/send` — client pushes a transport packet to the server.
  - `GET /api/recv` — client polls for queued packets addressed to its session.
  - `GET /api/status` — health check (active sessions, buffer size).
- **Session-based client tracking** (not IP-based) using Flask sessions and cookies, so multiple clients behind the same IP/NAT are tracked independently.

### Messaging Application
- `Server.py` — `GZMServer`, a select()-driven, multi-threaded server that registers clients, routes `HELLO`/`MODE_SELECT`/`MSG`/`FIN` messages, and broadcasts chat messages to all clients except the sender.
- `Client.py` — `GZMClient`, with a background receiver thread, a message queue, connect/disconnect handshake, and basic statistics (messages sent/received, connection time).

---

## Project Structure

```
secure-layered-protocol-suite/
├── src/
│   ├── TransportProtocol.py      # Header, ARQ, checksum (transport core)
│   ├── TransportProtocolApi.py   # tp_send / tp_recv — clean API for the app layer
│   ├── HttpsCarrier.py           # Flask-based HTTPS carrier (server + client)
│   ├── ApplicationProtocol.py    # Message types, security pipeline, AppMessage
│   ├── Server.py                 # GZMServer — multi-client messaging server
│   └── Client.py                 # GZMClient — messaging client
├── .gitignore
├── requirements.txt
├── LICENSE
└── README.md
```

---

## Requirements

- Python 3.7+
- `cryptography`
- `flask`
- `requests`

Install dependencies:

```bash
pip install -r requirements.txt
```

Standard library modules used (no installation needed): `socket`, `select`, `threading`, `queue`, `time`, `json`, `base64`, `zlib`, `random`, `uuid`, `urllib3`.

---

## Getting Started

```bash
# Clone the repository
git clone https://github.com/gizemezer/secure-layered-protocol-suite.git
cd secure-layered-protocol-suite

# Install dependencies
pip install -r requirements.txt
```

### Running the server
```python
from src.Server import GZMServer

server = GZMServer(mode='default', host='0.0.0.0', port=9000)  # or 'secure', 'obfs', 'secure_obfs'
server.start()
```

### Running a client
```python
from src.Client import GZMClient

client = GZMClient(mode='default', server_host='127.0.0.1', server_port=9000, username='Gizem')
client.connect()
client.send_message("Hello!")
print(client.wait_for_response(timeout=5.0))
client.disconnect()
```

For `obfs` and `secure_obfs` modes, the server automatically starts a Flask HTTPS endpoint on `https_port` (default `8443`) using a self-signed certificate, and the client communicates with it via HTTPS polling instead of raw UDP.

---

## Protocol Specification

### Transport Layer — Header Format (20 bytes)

| Offset | Size | Field | Description |
|---|---|---|---|
| 0 | 1 byte | `ver_flags` | High nibble = protocol version, low nibble = flags (`DATA`, `ACK`, `SYN`, `FIN`) |
| 1 | 1 byte | `seq` | Sequence number (0–255, wraps with modulo) |
| 2 | 1 byte | `ack` | Acknowledgment number |
| 3–4 | 2 bytes | `payload_len` | Payload length, big-endian |
| 5–8 | 4 bytes | `crc32` | CRC32 checksum over header (excluding this field) + payload |
| 9 | 1 byte | `window` | Window size (fixed at 1 — stop-and-wait) |
| 10 | 1 byte | `reserved` | Reserved for future use |
| 11–14 | 4 bytes | `timestamp` | Unix timestamp, big-endian |
| 15–18 | 4 bytes | `msg_id` | Application-layer message ID, big-endian |
| 19 | 1 byte | `padding` | Always `0` |

**Reliability (Stop-and-Wait ARQ):** the sender transmits one packet and waits for an ACK carrying `ack == (seq + 1) % 256`. If no valid ACK arrives within the timeout, the packet is retransmitted up to `max_retries` times before the send is considered failed.

**Error detection:** CRC32 is computed over the header (minus the CRC field itself) concatenated with the payload. On receipt, the checksum is recalculated and compared; a mismatch causes the packet to be silently discarded, which triggers a retransmission via the sender's ARQ timeout.

**Duplicate/out-of-order handling:** the receiver tracks an expected sequence number per source address. A packet whose `seq` doesn't match what's expected is not delivered to the application — instead, the last valid ACK is re-sent so the sender knows to retransmit or move on.

### Application Layer

**Versioning:** every `HELLO` message includes a protocol version.

**Handshake:**
```
Client → Server: HELLO        {greeting, username}
Server → Client: HELLO        {greeting, mode, server_time}
Client → Server: MODE_SELECT  {mode}
Server → Client: MODE_SELECT  {status: "ok", mode}  or  ERROR {error: "Mode mismatch..."}
```

**Message Types:**

| Type | Direction | Fields | Purpose |
|---|---|---|---|
| `HELLO` | both | `greeting`, `username` (client→server) / `mode`, `server_time` (server→client) | Connection initiation |
| `MODE_SELECT` | both | `mode` | Confirms the operation mode for the session |
| `MSG` | both | `text`, `sender` | Chat message |
| `ACK_MSG` | reserved | — | Reserved for explicit application-level acknowledgment |
| `ERROR` | server → client | `error` | Reports a protocol-level problem (e.g. mode mismatch) |
| `FIN` | both | `reason` | Clean connection termination |

**Security design:**
- Pre-shared 32-byte AES key (`Fernet`), used for `secure` and `secure_obfs` modes. In a production system this would be exchanged via a proper key-exchange protocol rather than hardcoded.
- XOR layer (fixed key) applied only in `secure_obfs` mode as an additional obfuscation step before AES encryption.
- Base64 encoding is applied in every mode as the final step before the data leaves the security layer, ensuring the transport layer always works with safely transportable bytes.

### HTTPS Carrier (OBFS modes)

| Endpoint | Method | Purpose |
|---|---|---|
| `/api/send` | POST | Client pushes a binary transport packet in the request body |
| `/api/recv` | GET | Client polls for a packet queued for its session (204 if none available) |
| `/api/status` | GET | Returns active session count and buffer size as JSON |

Each client is identified by a Flask session cookie (UUID), not by IP address, so multiple clients behind the same NAT/IP are tracked independently. The server uses self-signed TLS certificates generated on the fly (`ssl_context='adhoc'`).

---

## License

This project is licensed under the MIT License. See [LICENSE](LICENSE) for details.
