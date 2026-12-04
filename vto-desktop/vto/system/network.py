"""Enumerate the machine's network adapters for the 'Network & source' settings.

Returns a list of (label, value) pairs. The first entry is always the 'automatic'
choice. `value` is the interface name (e.g. 'en0') or "" for automatic. The selected
adapter is stored in config and used to steer NDI discovery toward the right network
when the Mac has several connections.
"""
from __future__ import annotations

import json
import os
import socket
from typing import List, Tuple

NDI_CONFIG_NAME = "ndi-config.v1.json"

AUTO_LABEL = "Automatisch (alle netwerken)"
AUTO_VALUE = ""


def _is_loopback(name: str) -> bool:
    # macOS/Linux 'lo', 'lo0'; Windows 'Loopback Pseudo-Interface 1'.
    low = name.lower()
    return low == "lo" or low.startswith("lo0") or "loopback" in low


def _broadcast(address: str, netmask: str, broadcast: str) -> str:
    # Windows reports no broadcast address; derive it from the netmask.
    if broadcast:
        return broadcast
    try:
        import ipaddress

        return str(ipaddress.IPv4Network(f"{address}/{netmask}", strict=False).broadcast_address)
    except Exception:
        return ""


def list_network_adapters() -> List[Tuple[str, str]]:
    adapters: List[Tuple[str, str]] = [(AUTO_LABEL, AUTO_VALUE)]
    try:
        import psutil  # type: ignore

        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
        for name in sorted(addrs.keys()):
            if _is_loopback(name):
                continue
            st = stats.get(name)
            if st is not None and not st.isup:
                # Still list it, but mark as down.
                down = " (uit)"
            else:
                down = ""
            ipv4 = ""
            for a in addrs.get(name, []):
                if a.family == socket.AF_INET and a.address and not a.address.startswith("127."):
                    ipv4 = a.address
                    break
            label = f"{name}{(' — ' + ipv4) if ipv4 else ''}{down}"
            adapters.append((label, name))
        return adapters
    except Exception:
        pass

    # Fallback without psutil: POSIX interface names only.
    try:
        for _idx, name in socket.if_nameindex():
            if _is_loopback(name):
                continue
            adapters.append((name, name))
    except Exception:
        pass
    return adapters


def adapter_ipv4(name: str) -> Tuple[str, str]:
    """(ipv4, broadcast) of an adapter, or ("", "") if unknown / no IPv4."""
    if not name:
        return "", ""
    try:
        import psutil  # type: ignore

        for a in psutil.net_if_addrs().get(name, []):
            if a.family == socket.AF_INET and a.address and not a.address.startswith("127."):
                return a.address, _broadcast(a.address, a.netmask or "", a.broadcast or "")
    except Exception:
        pass
    return "", ""


def build_ndi_config(ip: str) -> dict:
    """NDI SDK config restricting NDI to one adapter IP; empty ip = automatic."""
    if ip:
        return {"ndi": {"adapters": {"allowed": [ip]}}}
    return {"ndi": {}}


def apply_ndi_adapter(base_dir: str, adapter_name: str) -> str:
    """Write VTO's own ndi-config.v1.json and point NDI_CONFIG_DIR at it.

    Must run before the NDI runtime is first loaded (the SDK reads it at start-up).
    Returns the IP NDI is bound to, or "" for automatic (all networks).
    """
    ip, _bcast = adapter_ipv4(adapter_name)
    ndi_dir = os.path.join(base_dir, "ndi")
    os.makedirs(ndi_dir, exist_ok=True)
    with open(os.path.join(ndi_dir, NDI_CONFIG_NAME), "w", encoding="utf-8") as fh:
        json.dump(build_ndi_config(ip), fh, indent=2)
    os.environ["NDI_CONFIG_DIR"] = ndi_dir
    return ip


def default_gateway() -> str:
    """IPv4 default gateway ('' if unknown). macOS: `route -n get default`; Linux: /proc."""
    import subprocess
    import sys

    try:
        if sys.platform == "darwin":
            out = subprocess.run(["route", "-n", "get", "default"], capture_output=True, text=True, timeout=3).stdout
            for line in out.splitlines():
                if line.strip().startswith("gateway:"):
                    return line.split(":", 1)[1].strip()
        elif sys.platform.startswith("linux"):
            with open("/proc/net/route", encoding="ascii") as fh:
                for line in fh.readlines()[1:]:
                    f = line.split()
                    if f[1] == "00000000" and int(f[3], 16) & 2:
                        return socket.inet_ntoa(bytes.fromhex(f[2])[::-1])
    except Exception:  # noqa: BLE001
        pass
    return ""


def local_network_blocked(hosts=(), timeout: float = 1.5) -> bool:
    """True when this process may not reach the local network (macOS 'Local Network' privacy).

    A denied app gets EHOSTUNREACH at once, even for the router. Refused, accepted or timed
    out connections all prove the packets were allowed out.
    """
    import time

    from ..video.streamcheck import UNREACHABLE

    targets = [h for h in list(hosts) + [default_gateway()] if h]
    for host in targets[:3]:
        t0 = time.monotonic()
        try:
            socket.create_connection((host, 80), timeout=timeout).close()
            return False
        except OSError as exc:
            # an offline host also ends unreachable, but only after ARP gives up (seconds)
            if exc.errno not in UNREACHABLE or time.monotonic() - t0 > 0.5:
                return False
    return bool(targets)
