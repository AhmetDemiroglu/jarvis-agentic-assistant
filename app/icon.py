"""Basit ozgun simge: koyu zemin, turkuaz halka ve cekirdek. sips + iconutil ile .icns uretir."""
import math, os, struct, subprocess, sys, tempfile, zlib

def png(n):
    rows = bytearray()
    c = (n - 1) / 2
    for y in range(n):
        rows.append(0)
        for x in range(n):
            d = math.hypot(x - c, y - c) / (n / 2)
            ring = max(0, 1 - abs(d - .62) / .035) + .6 * max(0, 1 - abs(d - .78) / .015)
            core = max(0, 1 - d / .3) ** 1.5
            g = min(1, ring + core)
            a = 255 if d < .92 else 0
            rows += bytes((int(3 + 76 * g), int(9 + 218 * g), int(12 + 196 * g), a))
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(bytes(rows), 9)) + chunk(b"IEND", b"")

d = tempfile.mkdtemp() + "/Jarvis.iconset"
os.makedirs(d)
base = d + "/base.png"
open(base, "wb").write(png(512))
for s in (16, 32, 128, 256, 512):
    subprocess.run(["sips", "-z", str(s), str(s), base, "--out", "%s/icon_%dx%d.png" % (d, s, s)], capture_output=True)
    if s <= 256:
        subprocess.run(["sips", "-z", str(s * 2), str(s * 2), base, "--out", "%s/icon_%dx%d@2x.png" % (d, s, s)], capture_output=True)
os.remove(base)
subprocess.run(["iconutil", "-c", "icns", d, "-o", sys.argv[1]], check=True)
