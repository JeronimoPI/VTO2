"""ZowieCam control over VISCA-over-IP (UDP/TCP) with an optional HTTP fallback.

The control bar sends normalised integer values for shutter, gain, exposure (iris),
white balance, gamma and noise reduction; this controller translates them into VISCA
CAM_ commands. VISCA command bytes follow the common Sony/VISCA convention used by most
PTZ cameras. Gamma has no universal VISCA opcode, so it is sent via the HTTP endpoint
when an http_base is configured.

IMPORTANT: ZowieCam firmware differs between models. Verify opcodes / HTTP paths against
your camera's manual and adjust the maps below if a control has no effect.
"""
from __future__ import annotations

import socket
from typing import Optional

# VISCA-over-IP payload header (8 bytes): type 0x0100, length, sequence number.
_VISCA_PORT_DEFAULT = 52381


def _visca_ip_packet(payload: bytes, seq: int) -> bytes:
    header = bytes([0x01, 0x00, (len(payload) >> 8) & 0xFF, len(payload) & 0xFF])
    header += seq.to_bytes(4, "big")
    return header + payload


def _cam_command(body: bytes) -> bytes:
    # Address byte 0x81 = controller(0) -> camera(1), then 01 04 .. FF payload.
    return bytes([0x81]) + body + bytes([0xFF])


def _two_nibbles(value: int) -> bytes:
    value &= 0xFF
    return bytes([(value >> 4) & 0x0F, value & 0x0F])


class ZowieCamController:
    def __init__(self, host: str, port: int = _VISCA_PORT_DEFAULT,
                 protocol: str = "visca-udp", http_base: Optional[str] = None):
        self.host = host
        self.port = int(port)
        self.protocol = protocol  # 'visca-udp' | 'visca-tcp' | 'http'
        self.http_base = http_base or None
        self._seq = 1

    # ---- transport -----------------------------------------------------------
    def _send_visca(self, body: bytes) -> None:
        if not self.host:
            raise RuntimeError("No camera address configured.")
        packet = _cam_command(body)
        if self.protocol == "visca-tcp":
            with socket.create_connection((self.host, self.port), timeout=1.5) as sock:
                sock.sendall(packet)
        else:  # visca-udp (default)
            payload = _visca_ip_packet(packet, self._seq)
            self._seq = (self._seq % 0xFFFFFFFF) + 1
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(1.0)
                sock.sendto(payload, (self.host, self.port))

    def _send_http(self, param: str, value: int) -> None:
        import requests  # lazy

        if not self.http_base:
            raise RuntimeError("No HTTP base URL configured for this control.")
        requests.get(self.http_base, params={param: value}, timeout=1.5)

    def ping(self, timeout: float = 1.0) -> bool:
        """True when the camera answers: VISCA power inquiry (81 09 04 00 FF) or the HTTP address.
        Uses its own socket, so it never delays a control command."""
        inquiry = bytes([0x81, 0x09, 0x04, 0x00, 0xFF])
        try:
            if self.protocol == "http":
                import requests  # lazy

                requests.get(self.http_base or f"http://{self.host}/", timeout=timeout)
                return True
            if self.protocol == "visca-tcp":
                with socket.create_connection((self.host, self.port), timeout=timeout) as sock:
                    sock.settimeout(timeout)
                    sock.sendall(inquiry)
                    return len(sock.recv(32)) > 0
            packet = bytes([0x01, 0x10, 0x00, len(inquiry)]) + (0xFFFFFFF0).to_bytes(4, "big") + inquiry
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.settimeout(timeout)
                sock.sendto(packet, (self.host, self.port))
                data, _addr = sock.recvfrom(64)
                return len(data) > 0
        except Exception:  # noqa: BLE001 - any network trouble = no answer
            return False

    # ---- controls ------------------------------------------------------------
    def set_shutter(self, value: int) -> None:
        # CAM_Shutter direct: 81 01 04 4A 00 00 0p 0q FF
        hi, lo = _two_nibbles(value)
        self._send_visca(bytes([0x01, 0x04, 0x4A, 0x00, 0x00, hi, lo]))

    def set_gain(self, value: int) -> None:
        # CAM_Gain direct: 81 01 04 4C 00 00 0p 0q FF
        hi, lo = _two_nibbles(value)
        self._send_visca(bytes([0x01, 0x04, 0x4C, 0x00, 0x00, hi, lo]))

    def set_exposure(self, value: int) -> None:
        # CAM_Iris direct: 81 01 04 4B 00 00 0p 0q FF
        hi, lo = _two_nibbles(value)
        self._send_visca(bytes([0x01, 0x04, 0x4B, 0x00, 0x00, hi, lo]))

    def set_white_balance(self, mode: int) -> None:
        # CAM_WB mode: 81 01 04 35 0m FF  (0 auto, 1 indoor, 2 outdoor, 5 manual ...)
        self._send_visca(bytes([0x01, 0x04, 0x35, mode & 0x0F]))

    def set_noise_reduction(self, level: int) -> None:
        # CAM_NR: 81 01 04 53 0p FF  (0 off .. 5 strong)
        self._send_visca(bytes([0x01, 0x04, 0x53, level & 0x0F]))

    def set_gamma(self, value: int) -> None:
        # No universal VISCA opcode for gamma -> prefer HTTP if available.
        if self.http_base:
            self._send_http("gamma", value)
        else:
            # Vendor-specific fallback often mapped to 81 01 04 5B 0p FF.
            self._send_visca(bytes([0x01, 0x04, 0x5B, value & 0x0F]))
