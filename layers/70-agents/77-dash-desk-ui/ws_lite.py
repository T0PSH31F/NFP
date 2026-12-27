#!/usr/bin/env python3
"""
Zero-dependency RFC 6455 WebSocket server & client primitives (Python stdlib only).
Used by the Unified Command Center (:3102) to:
  1. Connect upstream to Pi Durable's `hello -> snapshot -> deltas` WS (:8089/ws).
  2. Serve `hello -> snapshot -> deltas` WS streams + idempotent commands on :3102/ws.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import socket
import struct
import threading
import urllib.parse
from typing import Any

WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


def compute_accept_key(client_key: str) -> str:
    digest = hashlib.sha1((client_key.strip() + WS_GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


def _recv_exact(sock: socket.socket, n: int) -> bytes:
    buf = bytearray()
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("WebSocket EOF")
        buf.extend(chunk)
    return bytes(buf)


def encode_frame(opcode: int, payload: bytes, *, masked: bool = False) -> bytes:
    first = 0x80 | (opcode & 0x0F)
    length = len(payload)
    mask_bit = 0x80 if masked else 0x00
    header = bytearray([first])
    if length < 126:
        header.append(mask_bit | length)
    elif length < 65536:
        header.append(mask_bit | 126)
        header.extend(struct.pack("!H", length))
    else:
        header.append(mask_bit | 127)
        header.extend(struct.pack("!Q", length))

    if masked:
        mask_key = secrets.token_bytes(4)
        header.extend(mask_key)
        masked_payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        return bytes(header) + masked_payload
    return bytes(header) + payload


def read_frame(sock: socket.socket) -> tuple[int, bytes]:
    while True:
        hdr = _recv_exact(sock, 2)
        b1, b2 = hdr[0], hdr[1]
        opcode = b1 & 0x0F
        is_masked = bool(b2 & 0x80)
        length = b2 & 0x7F
        if length == 126:
            length = struct.unpack("!H", _recv_exact(sock, 2))[0]
        elif length == 127:
            length = struct.unpack("!Q", _recv_exact(sock, 8))[0]
        if length > 8 * 1024 * 1024:
            raise ValueError("WebSocket frame exceeds 8 MiB limit")
        mask_key = _recv_exact(sock, 4) if is_masked else b""
        payload = _recv_exact(sock, length) if length else b""
        if is_masked:
            payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
        if opcode == OP_PING:
            try:
                sock.sendall(encode_frame(OP_PONG, payload, masked=not is_masked))
            except OSError:
                pass
            continue
        if opcode == OP_PONG:
            continue
        return opcode, payload


class WebSocketServerConn:
    """Thread-safe server-side WebSocket connection wrapped around an upgraded socket."""

    def __init__(self, sock: socket.socket) -> None:
        self.sock = sock
        self._send_lock = threading.Lock()
        self.closed = False

    def send_text(self, text: str) -> None:
        if self.closed:
            raise ConnectionError("WebSocket closed")
        frame = encode_frame(OP_TEXT, text.encode("utf-8"), masked=False)
        with self._send_lock:
            self.sock.sendall(frame)

    def send_json(self, obj: Any) -> None:
        self.send_text(json.dumps(obj, ensure_ascii=False))

    def recv_json(self, timeout: float | None = None) -> dict[str, Any] | None:
        if timeout is not None:
            self.sock.settimeout(timeout)
        try:
            opcode, payload = read_frame(self.sock)
        except socket.timeout:
            return None
        if opcode == OP_CLOSE:
            self.close()
            raise ConnectionError("WebSocket closed by peer")
        if opcode != OP_TEXT:
            return None
        parsed = json.loads(payload.decode("utf-8"))
        return parsed if isinstance(parsed, dict) else {"value": parsed}

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            with self._send_lock:
                self.sock.sendall(encode_frame(OP_CLOSE, b"", masked=False))
        except OSError:
            pass
        try:
            self.sock.close()
        except OSError:
            pass


class WebSocketClient:
    """Minimal RFC 6455 client for connecting to ws://127.0.0.1:8089/ws or :3102/ws."""

    def __init__(self, url: str, timeout: float = 5.0, headers: dict[str, str] | None = None) -> None:
        self.url = url
        self.timeout = timeout
        self.extra_headers = headers or {}
        self.sock: socket.socket | None = None
        self._send_lock = threading.Lock()
        self.closed = False

    def connect(self) -> None:
        parsed = urllib.parse.urlparse(self.url)
        host = parsed.hostname or "127.0.0.1"
        port = parsed.port or (443 if parsed.scheme == "wss" else 80)
        path = parsed.path or "/"
        if parsed.query:
            path = f"{path}?{parsed.query}"

        sock = socket.create_connection((host, port), timeout=self.timeout)
        key = base64.b64encode(secrets.token_bytes(16)).decode("ascii")
        expected_accept = compute_accept_key(key)

        req_lines = [
            f"GET {path} HTTP/1.1",
            f"Host: {host}:{port}",
            "Upgrade: websocket",
            "Connection: Upgrade",
            f"Sec-WebSocket-Key: {key}",
            "Sec-WebSocket-Version: 13",
        ]
        for k, v in self.extra_headers.items():
            req_lines.append(f"{k}: {v}")
        req_bytes = ("\r\n".join(req_lines) + "\r\n\r\n").encode("ascii")
        sock.sendall(req_bytes)

        buf = bytearray()
        while b"\r\n\r\n" not in buf:
            chunk = sock.recv(4096)
            if not chunk:
                sock.close()
                raise ConnectionError("WebSocket handshake EOF")
            buf.extend(chunk)
            if len(buf) > 16384:
                sock.close()
                raise ValueError("WebSocket handshake header too large")

        head_raw, leftover = bytes(buf).split(b"\r\n\r\n", 1)
        lines = head_raw.decode("iso-8859-1").split("\r\n")
        if not lines or " 101 " not in lines[0]:
            sock.close()
            raise ConnectionError(f"WebSocket upgrade rejected: {lines[0] if lines else 'empty'}")

        resp_headers: dict[str, str] = {}
        for line in lines[1:]:
            if ":" in line:
                k, v = line.split(":", 1)
                resp_headers[k.strip().lower()] = v.strip()
        if resp_headers.get("sec-websocket-accept") != expected_accept:
            sock.close()
            raise ConnectionError("Invalid Sec-WebSocket-Accept header")

        self.sock = sock
        self._leftover = bytearray(leftover)

    def _read_exact_buffered(self, n: int) -> bytes:
        assert self.sock is not None
        out = bytearray()
        if self._leftover:
            take = min(n, len(self._leftover))
            out.extend(self._leftover[:take])
            del self._leftover[:take]
        while len(out) < n:
            chunk = self.sock.recv(n - len(out))
            if not chunk:
                raise ConnectionError("WebSocket EOF")
            out.extend(chunk)
        return bytes(out)

    def recv_json(self, timeout: float | None = 5.0) -> dict[str, Any]:
        assert self.sock is not None
        self.sock.settimeout(timeout)
        while True:
            hdr = self._read_exact_buffered(2)
            b1, b2 = hdr[0], hdr[1]
            opcode = b1 & 0x0F
            is_masked = bool(b2 & 0x80)
            length = b2 & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact_buffered(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact_buffered(8))[0]
            mask_key = self._read_exact_buffered(4) if is_masked else b""
            payload = self._read_exact_buffered(length) if length else b""
            if is_masked:
                payload = bytes(b ^ mask_key[i % 4] for i, b in enumerate(payload))
            if opcode == OP_PING:
                with self._send_lock:
                    self.sock.sendall(encode_frame(OP_PONG, payload, masked=True))
                continue
            if opcode == OP_PONG:
                continue
            if opcode == OP_CLOSE:
                self.close()
                raise ConnectionError("WebSocket closed by server")
            if opcode == OP_TEXT:
                parsed = json.loads(payload.decode("utf-8"))
                return parsed if isinstance(parsed, dict) else {"value": parsed}

    def send_json(self, obj: Any) -> None:
        assert self.sock is not None
        if self.closed:
            raise ConnectionError("WebSocket closed")
        frame = encode_frame(OP_TEXT, json.dumps(obj, ensure_ascii=False).encode("utf-8"), masked=True)
        with self._send_lock:
            self.sock.sendall(frame)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        if self.sock is not None:
            try:
                with self._send_lock:
                    self.sock.sendall(encode_frame(OP_CLOSE, b"", masked=True))
            except OSError:
                pass
            try:
                self.sock.close()
            except OSError:
                pass
