"""Enumerate the machine's network adapters for the 'Network & source' settings.

Returns a list of (label, value) pairs. The first entry is always the 'automatic'
choice. `value` is the interface name (e.g. 'en0') or "" for automatic. The selected
adapter is stored in config and used to steer NDI discovery toward the right network
when the Mac has several connections.
"""
from __future__ import annotations

import socket
from typing import List, Tuple

AUTO_LABEL = "Automatisch (alle netwerken)"
AUTO_VALUE = ""


def list_network_adapters() -> List[Tuple[str, str]]:
    adapters: List[Tuple[str, str]] = [(AUTO_LABEL, AUTO_VALUE)]
    try:
        import psutil  # type: ignore

        stats = psutil.net_if_stats()
        addrs = psutil.net_if_addrs()
        for name in sorted(addrs.keys()):
            if name == "lo" or name.startswith("lo"):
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
            if name == "lo" or name.startswith("lo"):
                continue
            adapters.append((name, name))
    except Exception:
        pass
    return adapters
