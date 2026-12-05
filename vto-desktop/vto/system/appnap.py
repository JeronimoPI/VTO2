"""macOS: keep App Nap and timer throttling away from VTO (capture + live view run in the background).

Uses NSProcessInfo.beginActivityWithOptions:reason: through the Objective-C runtime (ctypes,
no extra package). The returned activity is kept for the lifetime of the process.
"""
import ctypes
import ctypes.util
import sys

# NSActivityUserInitiated | NSActivityLatencyCritical
_OPTIONS = 0x00FFFFFF | 0xFF00000000
_activity = None


def disable_app_nap(reason: str = "VTO neemt video op en toont live beeld") -> bool:
    global _activity
    if sys.platform != "darwin" or _activity is not None:
        return _activity is not None
    try:
        objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
        ctypes.cdll.LoadLibrary(ctypes.util.find_library("Foundation"))
        objc.objc_getClass.restype = ctypes.c_void_p
        objc.sel_registerName.restype = ctypes.c_void_p
        send = objc.objc_msgSend
        send.restype = ctypes.c_void_p
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        info = send(objc.objc_getClass(b"NSProcessInfo"), objc.sel_registerName(b"processInfo"))
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_char_p]
        text = send(objc.objc_getClass(b"NSString"), objc.sel_registerName(b"stringWithUTF8String:"),
                    reason.encode("utf-8"))
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint64, ctypes.c_void_p]
        act = send(info, objc.sel_registerName(b"beginActivityWithOptions:reason:"), _OPTIONS, text)
        send.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        _activity = send(act, objc.sel_registerName(b"retain"))
        return bool(_activity)
    except Exception:  # noqa: BLE001
        return False
