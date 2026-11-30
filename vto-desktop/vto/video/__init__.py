"""Video pipeline: pluggable sources, a threaded capture + pre-roll buffer, and the clip
writer. OpenCV and the NDI runtime are imported lazily so the rest of the app can start
even when one backend is unavailable on the machine.
"""
