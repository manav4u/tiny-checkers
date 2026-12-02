import base64
import pathlib
import sys
import zlib

src = pathlib.Path(sys.argv[1]).read_text()
# Strip comment-only and blank lines to tighten compression
lines = [l for l in src.splitlines() if l.strip() and not l.lstrip().startswith("#")]
clean = "\n".join(lines).encode()
blob = base64.b85encode(zlib.compress(clean, 9)).decode("ascii")
out = f"import base64,zlib;exec(zlib.decompress(base64.b85decode({blob!r})))\n"
pathlib.Path(sys.argv[2]).write_bytes(out.encode("ascii"))
print(f"raw={len(clean)}B -> main.py={len(out)}B (headroom={4096 - len(out)}B)")
assert len(out) <= 4096, "Exceeds 4,096 byte cap!"
