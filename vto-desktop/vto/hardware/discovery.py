"""Find ZowieCam / PTZ cameras on the local network.

Two common discovery methods are tried at once:
  * VISCA-over-IP 'ENQ:network' broadcast on UDP 52380 (Sony-style, used by many PTZ cams)
  * ONVIF WS-Discovery multicast probe on 239.255.255.250:3702

Results are de-duplicated by IP; names containing 'zowie' are listed first. Optionally
restricted to one network adapter (its IP / broadcast address).
"""
from __future__ import annotations

import re
import select
import socket
import time
import uuid
from typing import Dict, List, Optional
from urllib.parse import unquote

VISCA_DISCOVERY_PORT = 52380
VISCA_ENQ = b"\x02ENQ:network\xff\x03"
WSD_ADDR = ("239.255.255.250", 3702)


def build_ws_probe(msg_id: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<e:Envelope xmlns:e="http://www.w3.org/2003/05/soap-envelope" '
        'xmlns:w="http://schemas.xmlsoap.org/ws/2004/08/addressing" '
        'xmlns:d="http://schemas.xmlsoap.org/ws/2005/04/discovery" '
        'xmlns:dn="http://www.onvif.org/ver10/network/wsdl">'
        f"<e:Header><w:MessageID>uuid:{msg_id}</w:MessageID>"
        "<w:To>urn:schemas-xmlsoap-org:ws:2005:04:discovery</w:To>"
        "<w:Action>http://schemas.xmlsoap.org/ws/2005/04/discovery/Probe</w:Action></e:Header>"
        "<e:Body><d:Probe><d:Types>dn:NetworkVideoTransmitter</d:Types></d:Probe></e:Body>"
        "</e:Envelope>"
    )


def parse_ws_discovery(xml_text: str, sender_ip: str) -> Optional[Dict[str, str]]:
    if "ProbeMatch" not in xml_text:
        return None
    ip = sender_ip
    xaddrs = re.search(r"XAddrs>([^<]+)<", xml_text)
    if xaddrs:
        m = re.search(r"https?://([0-9.]+)", xaddrs.group(1))
        if m:
            ip = m.group(1)
    name = ""
    scopes = re.search(r"Scopes[^>]*>([^<]+)<", xml_text)
    if scopes:
        for key in ("/name/", "/hardware/"):
            for s in scopes.group(1).split():
                if key in s:
                    name = unquote(s.split(key, 1)[1])
                    break
            if name:
                break
    return {"ip": ip, "name": name or "ONVIF-camera", "via": "ONVIF"}


def parse_visca_reply(data: bytes, sender_ip: str) -> Optional[Dict[str, str]]:
    if data == VISCA_ENQ or not data.startswith(b"\x02"):
        return None
    fields: Dict[str, str] = {}
    for part in data.strip(b"\x02\x03").split(b"\xff"):
        if b":" in part:
            k, v = part.split(b":", 1)
            fields[k.decode(errors="ignore").strip().upper()] = v.decode(errors="ignore").strip()
    if not fields or "ENQ" in fields:
        return None
    return {
        "ip": fields.get("IPADR") or sender_ip,
        "name": fields.get("NAME") or fields.get("MODEL") or "VISCA-camera",
        "via": "VISCA",
    }


def _open_visca_socket(bind_ip: str, broadcast: str) -> Optional[socket.socket]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        try:
            s.bind(("", VISCA_DISCOVERY_PORT))  # Sony-style replies are broadcast to 52380
        except OSError:
            s.bind((bind_ip, 0))
        s.sendto(VISCA_ENQ, (broadcast or "255.255.255.255", VISCA_DISCOVERY_PORT))
        return s
    except OSError:
        s.close()
        return None


def _open_wsd_socket(bind_ip: str) -> Optional[socket.socket]:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        if bind_ip:
            s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(bind_ip))
        s.bind((bind_ip, 0))
        s.sendto(build_ws_probe(str(uuid.uuid4())).encode(), WSD_ADDR)
        return s
    except OSError:
        s.close()
        return None


def discover_cameras(bind_ip: str = "", broadcast: str = "", timeout: float = 2.5) -> List[Dict[str, str]]:
    found: Dict[str, Dict[str, str]] = {}
    socks = {}
    v = _open_visca_socket(bind_ip, broadcast)
    if v:
        socks[v] = "visca"
    w = _open_wsd_socket(bind_ip)
    if w:
        socks[w] = "wsd"
    end = time.time() + timeout
    try:
        while socks and time.time() < end:
            ready, _, _ = select.select(list(socks), [], [], max(0.0, end - time.time()))
            for s in ready:
                try:
                    data, addr = s.recvfrom(65535)
                except OSError:
                    continue
                if socks[s] == "visca":
                    item = parse_visca_reply(data, addr[0])
                else:
                    item = parse_ws_discovery(data.decode(errors="ignore"), addr[0])
                if item and (item["ip"] not in found or found[item["ip"]]["name"].endswith("-camera")):
                    found[item["ip"]] = item
    finally:
        for s in socks:
            s.close()
    return sorted(found.values(), key=lambda c: ("zowie" not in c["name"].lower(), c["ip"]))
