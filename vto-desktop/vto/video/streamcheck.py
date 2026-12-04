"""Stream URL clean-up and a fast RTSP reachability check with clear Dutch messages.

OpenCV only says "could not open". Before handing the URL to FFmpeg we check the TCP port
and send an RTSP DESCRIBE, so the user learns *why*: wrong address, port, path, login, or
macOS blocking local network access for VTO.
"""
from __future__ import annotations

import errno
import re
import socket
import sys
import time
from typing import Tuple
from urllib.parse import urlsplit, urlunsplit

DEFAULT_PORTS = {"rtsp": 554, "rtsps": 322, "http": 80, "https": 443}
# EHOSTUNREACH / ENETUNREACH: macOS returns these at once when Local Network access is denied.
UNREACHABLE = {errno.EHOSTUNREACH, errno.ENETUNREACH, 65, 51, 10065, 10051}

MAC_PERMISSION_HINT = (
    "macOS blokkeert waarschijnlijk de toegang tot het lokale netwerk voor VTO.\n"
    "Zet ze aan via Systeeminstellingen → Privacy en beveiliging → Lokaal netwerk → VTO.\n"
    "Staat VTO er niet tussen of staat het al aan: sluit VTO, zet VTO.app in de map "
    "Apps (niet vanuit Downloads of de schijfkopie starten), open VTO opnieuw en kies "
    "'Sta toe'. Na een update van VTO moet je de schakelaar soms uit en weer aan zetten."
)


def normalize_stream_url(url: str) -> str:
    """'//host/x', 'host/x', 'rtsp:/host', 'RTSP://host' -> 'rtsp://host/x'."""
    u = (url or "").strip().strip('"').strip("'")
    if not u:
        return ""
    m = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):/*(.*)$", u)
    if m and m.group(1).lower() in DEFAULT_PORTS:
        return f"{m.group(1).lower()}://{m.group(2)}"
    if re.match(r"^[A-Za-z]:[\\/]", u) or u.startswith(("/Users", "/Volumes", "./", "~")):
        return u                                    # a local file path
    return "rtsp://" + u.lstrip("/")


def mask_url(url: str) -> str:
    """Hide the password in messages."""
    return re.sub(r"(://[^:/@]+:)[^@]*@", r"\1***@", url or "")


def _host_port(url: str) -> Tuple[str, int]:
    parts = urlsplit(url)
    return parts.hostname or "", parts.port or DEFAULT_PORTS.get(parts.scheme, 554)


def _describe_url(url: str) -> str:
    """URL without user:password (sent in the RTSP request line)."""
    p = urlsplit(url)
    netloc = p.hostname + (f":{p.port}" if p.port else "") if p.hostname else p.netloc
    return urlunsplit((p.scheme, netloc, p.path or "/", p.query, ""))


def check_rtsp(url: str, timeout: float = 4.0) -> Tuple[bool, str]:
    """(ok, message). ok=False only for problems FFmpeg cannot solve itself."""
    host, port = _host_port(url)
    if not host:
        return False, f"Ongeldig stream-adres: {mask_url(url)}"
    t0 = time.monotonic()
    try:
        sock = socket.create_connection((host, port), timeout=timeout)
    except socket.gaierror:
        return False, f"De naam '{host}' is onbekend op dit netwerk. Gebruik het IP-adres van de camera."
    except socket.timeout:
        return False, (f"Geen antwoord van {host}:{port} binnen {timeout:.0f} s. Staat de camera aan en "
                       "zit deze computer op hetzelfde netwerk (zelfde netwerkkaart/subnet)?")
    except ConnectionRefusedError:
        return False, (f"{host} weigert poort {port}. Klopt de poort in het adres? RTSP gebruikt meestal 554.")
    except OSError as exc:
        if exc.errno in UNREACHABLE:
            msg = f"{host} is niet bereikbaar vanaf deze computer ({exc.strerror})."
            # Denied by macOS privacy: immediate. Camera off-line: only after ARP gives up.
            if sys.platform == "darwin" and time.monotonic() - t0 < 0.5:
                return False, msg + "\n\n" + MAC_PERMISSION_HINT
            return False, msg + " Staat de camera aan en zit de computer op hetzelfde netwerk?"
        return False, f"Verbinden met {host}:{port} mislukt: {exc}"
    try:
        sock.settimeout(timeout)
        req = (f"DESCRIBE {_describe_url(url)} RTSP/1.0\r\nCSeq: 1\r\nAccept: application/sdp\r\n"
               "User-Agent: VTO\r\n\r\n")
        sock.sendall(req.encode())
        status = sock.recv(4096).split(b"\r\n", 1)[0].decode("latin-1", "replace")
    except OSError:
        return True, ""                             # port is open; let FFmpeg try
    finally:
        sock.close()
    m = re.match(r"RTSP/\d\.\d\s+(\d{3})", status)
    code = int(m.group(1)) if m else 0
    if code == 404:
        return False, (f"De camera kent het pad '{urlsplit(url).path}' niet (404). "
                       "Kopieer het volledige adres uit VLC.")
    if code == 401 and not urlsplit(url).username:
        return False, ("De camera vraagt een gebruikersnaam en wachtwoord. "
                       "Gebruik rtsp://gebruiker:wachtwoord@" + f"{host}:{port}{urlsplit(url).path}")
    return True, ""
