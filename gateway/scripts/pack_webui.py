"""Pack gateway/data/{index.html,app.css,app.js} into gzipped arrays in
gateway/src/firmware/WebAssets.hpp (runs both standalone and as a PlatformIO pre-script)."""

from __future__ import annotations

import gzip
import inspect
from pathlib import Path

_SCRIPT_FILE = Path(inspect.getfile(lambda: None)).resolve()
ROOT = _SCRIPT_FILE.parents[1]
DATA_DIR = ROOT / "data"
HEADER_OUT = ROOT / "src" / "firmware" / "WebAssets.hpp"

FILES = [
    ("/index.html", "text/html; charset=utf-8", DATA_DIR / "index.html"),
    ("/app.css", "text/css; charset=utf-8", DATA_DIR / "app.css"),
    ("/app.js", "application/javascript; charset=utf-8", DATA_DIR / "app.js"),
]


def _format_byte_array(data: bytes) -> str:
    rows = []
    for i in range(0, len(data), 16):
        chunk = ", ".join(f"0x{b:02x}" for b in data[i : i + 16])
        rows.append(f"    {chunk},")
    return "\n".join(rows)


def build_cpp_header() -> str:
    lines = [
        "#pragma once",
        "// clang-format off",
        "",
        "#include <cstddef>",
        "#include <cstdint>",
        "",
        "namespace gateway::firmware::web_assets {",
        "",
    ]
    for route, _, path in FILES:
        ident = route.strip("/").replace(".", "_")
        raw = path.read_bytes()
        gz = gzip.compress(raw, compresslevel=9, mtime=0)
        lines.append(f"// {path.name}: {len(raw)} B raw -> {len(gz)} B gzip")
        lines.append(f"inline constexpr std::uint8_t {ident}_data[] = {{")
        lines.append(_format_byte_array(gz))
        lines.append("};")
        lines.append(f"inline constexpr std::size_t {ident}_size = sizeof({ident}_data);")
        lines.append("")
    lines.append("}")
    lines.append("// clang-format on")
    lines.append("")
    return "\n".join(lines)


def main() -> None:
    hdr = build_cpp_header()
    if not HEADER_OUT.exists() or HEADER_OUT.read_text(encoding="utf-8") != hdr:
        HEADER_OUT.write_text(hdr, encoding="utf-8")
    if __name__ == "__main__":
        total_raw = sum(p.stat().st_size for _, _, p in FILES)
        total_gz = sum(len(gzip.compress(p.read_bytes(), compresslevel=9, mtime=0)) for _, _, p in FILES)
        print(f"Wrote {HEADER_OUT} ({total_raw} B raw -> {total_gz} B gzip)")


main()
