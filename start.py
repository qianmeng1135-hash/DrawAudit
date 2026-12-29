"""Interactive local launcher for an extracted source tree."""

from pathlib import Path

from drawaudit.__main__ import main

HERE = Path(__file__).resolve().parent


def _ask_path(label: str) -> str:
    text = input(f"请把{label}拖到此窗口或粘贴完整路径，按回车确认\n").strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in ("'", '"'):
        text = text[1:-1]
    return text


def launch() -> int:
    print(
        "DrawAudit   离线历史审计\n"
        "  1   体验设备告警示例（直接按回车）\n"
        "  2   体验历史表格核验示例\n"
        "  3   核验自己的二元事件 CSV\n"
        "  4   核验自己的排列三 v15 完整历史目录（含表 28、30）\n"
        "  5   检查一份已有的本地报告\n"
        "  Q   退出\n"
        "示例使用合成数据。新报告保存在当前工作目录的 reports 下。"
    )
    try:
        choice = input("选择 1 到 5 或 Q  ").strip().lower()
        if choice == "q":
            return 0
        if choice in ("", "1"):
            return main(["binary", str(HERE / "examples" / "events.csv"), "--open"])
        if choice == "2":
            return main(
                ["v15", str(HERE / "examples" / "v15"), "--warmup", "2", "--cross-check", "--open"]
            )
        if choice not in ("3", "4", "5"):
            print("选项无效。")
            return 2
        label = {"3": "CSV 文件", "4": "v15 项目文件夹", "5": "报告文件夹"}[choice]
        path = _ask_path(label)
        if not path:
            print("已取消。")
            return 0
        # User text becomes a single path argument, never a shell command.
        source = str(Path(path).expanduser().absolute())
        if choice == "3":
            return main(["binary", source, "--open"])
        if choice == "4":
            return main(["v15", source, "--cross-check", "--open"])
        return main(["verify", source])
    except (EOFError, KeyboardInterrupt):
        print("\n已取消。")
        return 0
    except (OSError, RuntimeError, ValueError):
        print("路径不可用，请检查后再试。")
        return 2


if __name__ == "__main__":
    raise SystemExit(launch())
