"""
Outline generation and interactive editing.

The outline is a structured dict:
{
    "title": str,
    "genre": str,
    "theme": str,
    "setting": str,
    "characters": [{"name": str, "role": str, "description": str}, ...],
    "chapters": [
        {
            "number": int,
            "title": str,
            "summary": str,        # 100-200 chars, used for context injection
            "target_words": int,   # target word count for this chapter
        },
        ...
    ]
}
"""
import json
import re
import tempfile
import os
import subprocess
import anthropic
from claude_client import stream_completion, get_client

OUTLINE_SYSTEM = """你是一位专业的中文小说策划编辑。你的任务是根据用户的创意，生成结构完整、逻辑严密的长篇小说大纲。

输出格式要求：严格输出合法 JSON，不要有任何额外文字。JSON 结构如下：
{
  "title": "小说标题",
  "genre": "类型（如：玄幻、都市、悬疑、言情等）",
  "theme": "核心主题（一句话）",
  "setting": "世界观与背景设定（200字以内）",
  "characters": [
    {"name": "角色名", "role": "主角/配角/反派等", "description": "角色描述（50字以内）"}
  ],
  "chapters": [
    {
      "number": 1,
      "title": "章节标题",
      "summary": "本章剧情摘要（100-150字，需包含关键事件、人物行动和情感变化）",
      "target_words": 4000
    }
  ]
}

要求：
1. 章节数量在 25-35 章之间，每章目标字数 3000-5000，总字数不少于 10 万字
2. 章节摘要必须具体，包含具体的情节转折，不能只有空泛描述
3. 故事结构完整：起承转合，要有明确的高潮和结局
4. 人物性格鲜明，有成长弧线
5. 每章之间有强烈的逻辑关联和故事驱动力"""

REFINE_SYSTEM = """你是一位专业的中文小说策划编辑。用户对大纲有修改意见，请根据用户的反馈修改大纲。
保持原有 JSON 结构，只修改用户指出的部分。输出严格合法 JSON，不要有任何额外文字。"""


def _extract_json(text: str) -> dict:
    """Extract and parse JSON from a response that might have extra text."""
    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Find JSON block
    match = re.search(r"\{[\s\S]*\}", text)
    if match:
        try:
            return json.loads(match.group())
        except json.JSONDecodeError:
            pass

    raise ValueError("Could not parse JSON from response:\n" + text[:500])


def generate_outline(client: anthropic.Anthropic, user_idea: str) -> dict:
    """Generate an initial novel outline from the user's idea."""
    print("\n[大纲生成中，请稍候...]\n")
    messages = [{"role": "user", "content": f"用户创意：{user_idea}\n\n请生成完整的长篇小说大纲。"}]
    raw = stream_completion(client, OUTLINE_SYSTEM, messages, print_stream=False)
    outline = _extract_json(raw)
    return outline


def display_outline(outline: dict) -> None:
    """Pretty-print the outline for the user."""
    print("\n" + "=" * 60)
    print(f"《{outline['title']}》")
    print(f"类型：{outline['genre']}　　主题：{outline['theme']}")
    print(f"\n【背景设定】\n{outline['setting']}")
    print("\n【主要角色】")
    for c in outline["characters"]:
        print(f"  · {c['name']}（{c['role']}）：{c['description']}")
    total_words = sum(ch["target_words"] for ch in outline["chapters"])
    print(f"\n【章节列表】（共 {len(outline['chapters'])} 章，目标总字数约 {total_words:,}）")
    for ch in outline["chapters"]:
        print(f"\n  第{ch['number']}章 《{ch['title']}》（目标 {ch['target_words']} 字）")
        print(f"  {ch['summary']}")
    print("\n" + "=" * 60)


def _open_editor_for_outline(outline: dict) -> dict:
    """Open the outline in a text editor for manual editing."""
    json_str = json.dumps(outline, ensure_ascii=False, indent=2)
    editor = os.environ.get("EDITOR", "nano")
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    ) as f:
        f.write(json_str)
        tmp_path = f.name
    try:
        subprocess.call([editor, tmp_path])
        with open(tmp_path, encoding="utf-8") as f:
            content = f.read()
        return _extract_json(content)
    finally:
        os.unlink(tmp_path)


def interactive_outline_editing(client: anthropic.Anthropic, outline: dict) -> dict:
    """
    Interactive loop: show outline, let user approve or request changes.
    Returns the final approved outline.
    """
    while True:
        display_outline(outline)
        print("\n请选择操作：")
        print("  1. 确认大纲，开始写作")
        print("  2. 用文字描述修改意见（Claude 帮你改）")
        print("  3. 直接编辑 JSON 大纲")
        choice = input("\n输入选项（1/2/3）：").strip()

        if choice == "1":
            print("\n大纲已确认，即将开始写作...\n")
            return outline

        elif choice == "2":
            feedback = input("请输入你的修改意见：").strip()
            if not feedback:
                continue
            print("\n[正在根据你的意见修改大纲...]\n")
            messages = [
                {
                    "role": "user",
                    "content": (
                        f"当前大纲：\n{json.dumps(outline, ensure_ascii=False, indent=2)}"
                        f"\n\n用户修改意见：{feedback}\n\n请输出修改后的完整大纲 JSON。"
                    ),
                }
            ]
            raw = stream_completion(
                client, REFINE_SYSTEM, messages, print_stream=False
            )
            try:
                outline = _extract_json(raw)
                print("[大纲已更新]")
            except ValueError as e:
                print(f"[解析失败，请重试] {e}")

        elif choice == "3":
            try:
                outline = _open_editor_for_outline(outline)
                print("[大纲已从编辑器更新]")
            except Exception as e:
                print(f"[编辑失败] {e}")

        else:
            print("无效选项，请重新输入。")
