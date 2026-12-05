import sys, math, traceback
sys.path.insert(0, "/app/vto-desktop")
import numpy as np
from vto.core.reference import Reference

def mk(p, ref_cm=20.0):
    r = Reference(ref_cm=ref_cm)
    for i, xy in p.items():
        r.set_point(i, xy)
    return r

def run(name, fn):
    try:
        print(name, "->", fn())
    except Exception as e:
        print(name, "-> EXCEPTION", type(e).__name__, e)

# customer case
cust = {1: (930, 215), 2: (950, 600), 3: (1050, 212), 4: (1262, 598)}
r = mk(cust)
run("cust p3", lambda: r.signed_cm(cust[3]))
run("cust p4", lambda: r.signed_cm(cust[4]))
run("cust mid34", lambda: [round(r.signed_cm((cust[3][0]+t*(cust[4][0]-cust[3][0]), cust[3][1]+t*(cust[4][1]-cust[3][1]))),3) for t in np.linspace(0,1,6)])
run("cust p1/p2", lambda: (r.signed_cm(cust[1]), r.signed_cm(cust[2])))
run("cust other side", lambda: r.signed_cm((850, 400)))
run("cust foul at 0 line", lambda: r.is_foul((940, 407.5)))
# swapped 3/4
sw = dict(cust); sw[3], sw[4] = cust[4], cust[3]
r2 = mk(sw)
run("swapped p3/p4", lambda: (r2.signed_cm(sw[3]), r2.signed_cm(sw[4]), r2.signed_cm((850,400))))
# 1/2 swapped too
sw2 = {1: cust[2], 2: cust[1], 3: cust[4], 4: cust[3]}
run("all swapped", lambda: (mk(sw2).signed_cm(cust[3]), mk(sw2).signed_cm((850,400))))
# degenerate
for nm, pts in {
    "p1==p2": {1: (100, 100), 2: (100, 100), 3: (200, 100), 4: (200, 300)},
    "p3==p4": {1: (100, 100), 2: (100, 300), 3: (200, 200), 4: (200, 200)},
    "34 on null": {1: (100, 100), 2: (100, 300), 3: (100, 150), 4: (100, 250)},
    "collinear 3": {1: (100, 100), 2: (100, 300), 3: (100, 400), 4: (200, 300)},
    "very close": {1: (100, 100), 2: (100.5, 100.2), 3: (101, 100), 4: (101.2, 100.6)},
    "3,4 straddle null": {1: (100, 100), 2: (100, 300), 3: (150, 100), 4: (50, 300)},
    "head-on": {1: (100, 300), 2: (500, 300), 3: (100, 250), 4: (500, 250)},
}.items():
    rr = mk(pts)
    run(nm + " plane", lambda: rr.plane_map() is not None)
    run(nm + " signed", lambda: rr.signed_cm((300, 300)))
    run(nm + " foul", lambda: rr.is_foul((300, 300)))
    run(nm + " scale", lambda: rr.scale_cm_per_px())

# extreme perspective + beyond horizon
ext = {1: (600, 700), 2: (700, 300), 3: (900, 700), 4: (710, 300)}
re_ = mk(ext)
run("extreme p3/p4", lambda: (re_.signed_cm(ext[3]), re_.signed_cm(ext[4])))
run("extreme sweep", lambda: [round(re_.signed_cm((x, 200)), 1) for x in range(0, 1300, 100)])
run("extreme far", lambda: [round(re_.signed_cm((700, y)), 1) for y in (0, 100, 200, 280, 300)])

# cache invalidation
r3 = mk(cust)
a = r3.signed_cm(cust[4]); r3.ref_cm = 30.0; b = r3.signed_cm(cust[4]); r3.set_point(4, (1300, 598)); c = r3.signed_cm((1300, 598))
print("cache", a, b, c)

# ---- simulate a pinhole camera to check "real perpendicular distance" with sloppy clicks
def cam(f=1000, cx=640, cy=360, yaw=40, pitch=35, dist=250):
    yw, pt = math.radians(yaw), math.radians(pitch)
    # camera position looking at origin
    C = np.array([dist*math.sin(yw)*math.cos(pt), -dist*math.cos(yw)*math.cos(pt), dist*math.sin(pt)])
    z = -C/np.linalg.norm(C); x = np.cross(z, [0, 0, 1.0]); x /= np.linalg.norm(x); y = np.cross(z, x)
    R = np.vstack([x, y, z])
    def proj(X, Y):
        p = R @ (np.array([X, Y, 0.0]) - C)
        return (f*p[0]/p[2]+cx, f*p[1]/p[2]+cy)
    return proj

P = cam()
# world: null line along X axis (Y=0) from X=-60..60, board line Y=20 (board side = +Y)
def err_case(label, p3x=-60, p4x=60, p1x=-60, p2x=60, click_noise=0.0):
    rng = np.random.default_rng(1)
    pts = {1: P(p1x, 0), 2: P(p2x, 0), 3: P(p3x, 20), 4: P(p4x, 20)}
    pts = {k: (v[0]+rng.normal()*click_noise, v[1]+rng.normal()*click_noise) for k, v in pts.items()}
    rr = mk(pts)
    errs = []
    for X in (-50, 0, 50):
        for Y in (-20, 10, 20, 40, 60):
            errs.append(abs(rr.signed_cm(P(X, Y)) - Y))
    print(f"{label}: max err {max(errs):.2f} cm")

err_case("exact opposite")
err_case("3 shifted 5cm (parallelogram? no, trapezoid)", p3x=-55)
err_case("both shifted 5cm (parallelogram)", p3x=-55, p4x=65)
err_case("board 10cm shorter each side", p3x=-50, p4x=50)
err_case("click noise 2px", click_noise=2.0)
