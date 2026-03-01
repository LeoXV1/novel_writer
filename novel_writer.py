"""
Novel Writer — Main orchestrator.

Usage:
    python novel_writer.py
    python novel_writer.py --resume output/my_novel/

Flow:
    1. User provides an initial idea.
    2. Claude generates a detailed outline.
    3. User reviews and approves/modifies the outline interactively.
    4. Claude writes each chapter one by one, with automatic context management.
    5. Progress is saved after each chapter (crash-safe resume).
    6. Final novel is assembled and saved as a single text file.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from claude_client import get_client
from context_manager import ContextManager
from outline_generator import generate_outline, interactive_outline_editing
from chapter_writer import write_chapter


# ---------------------------------------------------------------------------
# Persistence helpers
# ---------------------------------------------------------------------------

def _safe_name(title: str) -> str:
    """Convert a novel title to a filesystem-safe directory name."""
    safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in title)
    return safe.strip().replace(" ", "_")[:40]


def _output_dir(title: str, base: str = "output") -> Path:
    return Path(base) / _safe_name(title)


def save_progress(out_dir: Path, outline: dict, chapters: list[tuple[int, str, str]]) -> None:
    """Save current progress so we can resume later."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "outline.json", "w", encoding="utf-8") as f:
        json.dump(outline, f, ensure_ascii=False, indent=2)
    for num, title, text in chapters:
        fname = out_dir / f"chapter_{num:03d}.txt"
        with open(fname, "w", encoding="utf-8") as f:
            f.write(f"第{num}章 {title}\n\n{text}")


def load_progress(out_dir: Path) -> tuple[dict, list[tuple[int, str, str]]]:
    """Load a previously saved session."""
    with open(out_dir / "outline.json", encoding="utf-8") as f:
        outline = json.load(f)
    chapters = []
    for ch in outline["chapters"]:
        fname = out_dir / f"chapter_{ch['number']:03d}.txt"
        if fname.exists():
            with open(fname, encoding="utf-8") as f:
                lines = f.readlines()
            # First line is "第N章 title", rest is body
            body = "".join(lines[2:]) if len(lines) > 2 else ""
            chapters.append((ch["number"], ch["title"], body))
    return outline, chapters


def assemble_novel(out_dir: Path, outline: dict, chapters: list[tuple[int, str, str]]) -> Path:
    """Assemble all chapters into a single novel file."""
    novel_path = out_dir / f"{_safe_name(outline['title'])}_full.txt"
    with open(novel_path, "w", encoding="utf-8") as f:
        f.write(f"《{outline['title']}》\n")
        f.write(f"类型：{outline['genre']}\n")
        f.write(f"主题：{outline['theme']}\n")
        f.write("\n" + "=" * 60 + "\n\n")
        for num, title, text in chapters:
            f.write(f"第{num}章　{title}\n\n")
            f.write(text.strip())
            f.write("\n\n" + "-" * 40 + "\n\n")
    total_chars = sum(len(t) for _, _, t in chapters)
    print(f"\n[小说已保存至 {novel_path}，共 {total_chars:,} 字]")
    return novel_path


# ---------------------------------------------------------------------------
# Main writing loop
# ---------------------------------------------------------------------------

def write_novel(client, outline: dict, out_dir: Path, resume_chapters: list) -> list:
    """
    Write all chapters. Resumes from where we left off.
    Returns list of (number, title, text) tuples.
    """
    ctx = ContextManager(client)
    chapters_done: list[tuple[int, str, str]] = []

    # If resuming, replay existing chapters into context
    done_numbers = {num for num, _, _ in resume_chapters}
    if resume_chapters:
        print(f"\n[继续上次进度，已完成 {len(resume_chapters)} 章]")
        for num, title, text in resume_chapters:
            ctx.add_chapter(num, title, text)
        chapters_done = list(resume_chapters)

    all_chapters = outline["chapters"]
    total = len(all_chapters)

    for i, ch_info in enumerate(all_chapters):
        if ch_info["number"] in done_numbers:
            continue

        next_ch = all_chapters[i + 1] if i + 1 < total else None
        num = ch_info["number"]
        title = ch_info["title"]

        print(f"\n{'='*60}")
        print(f"[{num}/{total}] 正在写作：第{num}章《{title}》")
        print(f"目标字数：{ch_info['target_words']}　本章摘要：{ch_info['summary'][:60]}...")
        stats = ctx.get_stats()
        print(
            f"[上下文状态] 完整章节:{stats['full_chapters_count']} "
            f"已压缩:{stats['summarized_chapters_count']} "
            f"前情摘要:{stats['story_so_far_chars']}字"
        )
        print(f"{'='*60}\n")

        text = write_chapter(client, ctx, outline, ch_info, next_ch)
        actual_chars = len(text)
        print(f"\n[第{num}章完成，实际字数：{actual_chars:,}]")

        ctx.add_chapter(num, title, text)
        chapters_done.append((num, title, text))

        # Save after every chapter (crash recovery)
        save_progress(out_dir, outline, chapters_done)

        # Brief pause to be kind to the API
        if i < total - 1:
            time.sleep(1)

    return chapters_done


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description="Claude AI 长篇小说生成器")
    parser.add_argument(
        "--resume",
        metavar="OUTPUT_DIR",
        help="从上次中断的进度继续，指定输出目录路径",
    )
    parser.add_argument(
        "--output-base",
        default="output",
        help="输出根目录（默认：output）",
    )
    args = parser.parse_args()

    print("\n" + "=" * 60)
    print("  Claude AI 长篇小说生成器")
    print("=" * 60)

    try:
        client = get_client()
    except EnvironmentError as e:
        print(f"\n[错误] {e}")
        sys.exit(1)

    # --- Resume mode ---
    if args.resume:
        out_dir = Path(args.resume)
        if not (out_dir / "outline.json").exists():
            print(f"[错误] 找不到进度文件：{out_dir / 'outline.json'}")
            sys.exit(1)
        outline, resume_chapters = load_progress(out_dir)
        print(f"\n[读取进度] 《{outline['title']}》，已完成 {len(resume_chapters)} 章")

    # --- New novel mode ---
    else:
        print("\n请描述你想写的小说（可以很模糊，比如：一个穿越到古代的现代人、一个宇宙探险故事等）：")
        user_idea = input("你的创意：").strip()
        if not user_idea:
            print("[错误] 请输入创意后再运行。")
            sys.exit(1)

        # Step 1: Generate outline
        outline = generate_outline(client, user_idea)

        # Step 2: Interactive editing
        outline = interactive_outline_editing(client, outline)

        # Create output directory
        out_dir = _output_dir(outline["title"], args.output_base)
        out_dir.mkdir(parents=True, exist_ok=True)
        print(f"\n[输出目录] {out_dir.resolve()}")

        resume_chapters = []

    # Step 3: Write chapters
    total_target = sum(ch["target_words"] for ch in outline["chapters"])
    print(f"\n开始写作《{outline['title']}》")
    print(f"共 {len(outline['chapters'])} 章，目标总字数：{total_target:,}\n")

    all_chapters = write_novel(client, outline, out_dir, resume_chapters)

    # Step 4: Assemble final novel
    novel_path = assemble_novel(out_dir, outline, all_chapters)
    total_chars = sum(len(t) for _, _, t in all_chapters)

    print("\n" + "=" * 60)
    print(f"写作完成！《{outline['title']}》")
    print(f"总字数：{total_chars:,} 字")
    print(f"完整文件：{novel_path.resolve()}")
    print("=" * 60)


if __name__ == "__main__":
    main()
