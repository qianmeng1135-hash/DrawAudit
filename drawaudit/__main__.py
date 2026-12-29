"""Command line entry point."""

import argparse
import io
import sys
from pathlib import Path

from . import AuditError, __version__, audit_binary, audit_folder, verify_report, write_report


def arguments() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="drawaudit", description="离线核验已结束的事件与历史回测")
    parser.add_argument("--version", action="version", version=f"DrawAudit {__version__}")
    sub = parser.add_subparsers(dest="action", required=True)
    binary = sub.add_parser("binary", help="比较同一事件的两列概率")
    binary.add_argument("csv", type=Path, help="UTF-8 事件文件")
    v15 = sub.add_parser("v15", help="核对 v15 的历史导出文件")
    v15.add_argument("folder", type=Path, help="包含 src 和回测结果的目录")
    v15.add_argument("--warmup", type=int, default=500, help="表 27 排除的预热行数，默认 500")
    v15.add_argument("--cross-check", action="store_true", help="同时与历史汇总表 28 和 30 对照")
    for action in (binary, v15):
        action.add_argument("--out", "-o", type=Path, help="新建输出目录，默认在 reports 下按 UTC 命名")
        action.add_argument("--open", action="store_true", help="核验后在默认浏览器打开本地 HTML")
    verify = sub.add_parser("verify", help="核验报告摘要并按当前版本重建网页比对")
    verify.add_argument("folder", type=Path, help="报告目录")
    return parser


def main(argv: list[str] | None = None) -> int:
    if argv is None:
        # In isolated mode Python ignores PYTHONUTF8. A redirected Windows
        # stream can then default to a code page that cannot print Chinese.
        for stream in (sys.stdout, sys.stderr):
            if isinstance(stream, io.TextIOWrapper):
                try:
                    "核验".encode(stream.encoding)
                except UnicodeEncodeError:
                    stream.reconfigure(encoding="utf-8", errors=stream.errors)
    args = arguments().parse_args(argv)
    try:
        if args.action == "verify":
            verify_report(args.folder)
            print("通过 SHA-256 和本版本网页重建核验")
            return 0
        if args.action == "binary":
            report = audit_binary(args.csv)
        else:
            report = audit_folder(args.folder, warmup=args.warmup, cross_check=args.cross_check)
        out = write_report(report, args.out)
        verify_report(out)
        w = report["windows"]["all"]
        print(f"已核对 {w['n']} 条记录，{len(report['windows'])} 个时间段")
        if args.action == "binary":
            print(f"Brier 分数  模型 {w['model']['brier']:.6f}  基线 {w['baseline']['brier']:.6f}")
        else:
            print(f"仅新命中 {w['paired']['wins']}  仅旧命中 {w['paired']['losses']}")
            if "cross_check_rows" in report:
                rows = report["cross_check_rows"]
                print(f"汇总表核验通过  28 表 {rows['28']} 行  30 表 {rows['30']} 行")
        index = out / "index.html"
        print(f"报告  {index}")
        if args.open:
            import webbrowser

            if not webbrowser.open(index.resolve().as_uri()):
                print("请手动打开上面的文件。", file=sys.stderr)
        return 0
    except AuditError as error:
        print(f"核验失败  {error}", file=sys.stderr)
        return 2
    except OSError as error:
        print(f"文件操作失败  {type(error).__name__}，请检查路径、权限和磁盘空间", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
