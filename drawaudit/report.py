"""Offline HTML and JSON reports, using only fixed local assets."""

import base64
import hashlib
import json
from datetime import datetime, timezone
from importlib.resources import files
from pathlib import Path

from . import __version__
from .common import AuditError, require

OUTPUTS = ("report.json", "index.html")
MANIFEST = "SHA256SUMS.txt"
MAX_FILE = 16 * 1024 * 1024


def _asset(name: str) -> str:
    return files("drawaudit").joinpath(name).read_text(encoding="utf-8")


def _checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _manifest(blobs: dict[str, bytes]) -> bytes:
    return "".join(f"{_checksum(blobs[k])}  {k}\n" for k in OUTPUTS).encode("ascii")


def _serialize(report: dict) -> dict[str, bytes]:
    # No path, user-controlled markup, or raw CSV data is part of this template.
    payload = json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2) + "\n"
    safe = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script = _asset("view.js")
    fingerprint = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
    html = (
        _asset("view.html")
        .replace("@@STYLES@@", _asset("view.css"))
        .replace("@@SCRIPT_HASH@@", fingerprint)
        .replace("@@SCRIPT@@", script)
        .replace("@@REPORT@@", safe)
    )
    return {"report.json": safe.encode("utf-8"), "index.html": html.encode("utf-8")}


def _destination(out: str | Path | None, kind: str) -> Path:
    if out is not None:
        target = Path(out)
        try:
            target.mkdir(parents=True, exist_ok=False)
        except FileExistsError as error:
            raise AuditError("输出位置已存在，请选新目录或省略 --out") from error
        return target
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    for n in range(1000):
        suffix = f"-{n}" if n else ""
        target = Path("reports") / f"{kind}-{stamp}{suffix}"
        try:
            target.mkdir(parents=True, exist_ok=False)
            return target
        except FileExistsError:
            continue
    raise AuditError("默认目录重名过多，请指定新的 --out")


def write_report(report: dict, out: str | Path | None = None) -> Path:
    """Create a new directory. The final manifest serves as a completion marker."""
    require(
        report.get("kind") in ("binary", "v15") and report.get("version") == __version__,
        "报告类型或版本不受支持",
    )
    blobs = _serialize(report)
    require(all(len(value) <= MAX_FILE for value in blobs.values()), "汇总报告超过大小限制")
    target = _destination(out, report["kind"])
    for name, data in (*blobs.items(), (MANIFEST, _manifest(blobs))):
        with (target / name).open("xb") as stream:
            stream.write(data)
    return target


def verify_report(folder: str | Path) -> None:
    """Check accidental damage and consistent rendering, never execute report code."""
    root = Path(folder)
    blobs = {}
    for name in (*OUTPUTS, MANIFEST):
        path = root / name
        require(path.is_file() and not path.is_symlink(), f"{name} 缺失或是链接")
        with path.open("rb") as stream:
            data = stream.read(MAX_FILE + 1)
        require(len(data) <= MAX_FILE, f"{name} 过大")
        blobs[name] = data
    stored = blobs.pop(MANIFEST)
    require(stored == _manifest(blobs), "SHA-256 不一致，文件可能不完整或被改动")
    try:
        report = json.loads(blobs["report.json"].decode("utf-8"))
        require(
            isinstance(report, dict)
            and report.get("version") == __version__
            and report.get("schema") == 1
            and report.get("kind") in ("binary", "v15"),
            "版本或结构不受支持，请使用生成报告时的同版本工具",
        )
        rendered = _serialize(report)
    except AuditError:
        raise
    except (ValueError, RecursionError) as error:
        raise AuditError("报告 JSON 无效") from error
    require(rendered == blobs, "网页与 JSON 按当前版本重建的结果不一致")
