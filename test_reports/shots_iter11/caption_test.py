import os, sys, tempfile
sys.path.insert(0, "/app/vto-desktop")
import numpy as np, cv2
from vto.core.results import ResultsStore, attempt_number, export_caption
from vto.video.interp import Timeline
from vto.video.slowmo import label_frame, export_slowmo
OUT = "/app/test_reports/shots_iter11"
d = tempfile.mkdtemp()
st = ResultsStore(os.path.join(d, "r.db"))
a = {"name": "TEST_Daniëlle de Vrïes", "bib": "123", "club": "AV Groningen"}
# 2 jumps last competition, 1 today in another competition
for i, comp in enumerate(["TEST_Comp A", "TEST_Comp A", "TEST_Comp B"]):
    jid = st.add_jump(f"/tmp/c{i}.mp4", a, {"competition": comp, "discipline": "Verspringen"})
st.set_measurement(jid, 3.1, True)
rows = st.jumps()
print("attempt in Comp B (expected 1):", attempt_number(rows, jid))
cap = export_caption(st.get(jid), attempt_number(rows, jid))
print("caption:", cap)
print("ascii:", cap.encode("ascii", "replace").decode())
# zero / valid
st.set_measurement(jid, 0.0, False); print("valid 0:", export_caption(st.get(jid), 1))
st.set_verdict(jid, "FOUL" if False else st.get(jid)["verdict"])
tl = Timeline(10, 120.0, 4)
img = np.full((720, 1280, 3), 200, np.uint8)
cv2.imwrite(f"{OUT}/caption_tag.png", label_frame(img, tl, 3, cap, tag=True))
cv2.imwrite(f"{OUT}/caption_notag.png", label_frame(img, tl, 3, cap, tag=False))
long = "TEST_" + "Heel Lange Naam " * 12 + "| Poging 3 | -12.4 cm | OVERTREDING"
cv2.imwrite(f"{OUT}/caption_long_small.png", label_frame(np.full((240, 320, 3), 200, np.uint8), tl, 3, long, tag=True))
p = export_slowmo(lambda v: img, tl, os.path.join(d, "TEST_out.mp4"), 0, 8, 30, label=False, caption=cap)
c = cv2.VideoCapture(p); ok, fr = c.read(); c.release()
print("exported", p, ok, "bottom-left dark bar:", ok and fr[700:715, 30:200].mean() < 120, "rest bright:", ok and fr[300:400, 600:700].mean() > 180)
cv2.imwrite(f"{OUT}/caption_exported_frame.png", fr)
