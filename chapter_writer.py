"""
Chapter writer: generates one chapter at a time with full context awareness.
"""
import anthropic
from context_manager import ContextManager
from claude_client import stream_completion

CHAPTER_SYSTEM = """你是一位才华横溢的中文长篇小说作家。你的任务是根据提供的背景信息和章节大纲，写出精彩、生动的小说章节。

写作要求：
1. **字数**：严格达到目标字数，不得少于目标字数的 90%
2. **叙事质量**：
   - 场景描写细腻，有画面感，善用感官细节
   - 人物对话自然流畅，符合各自性格
   - 心理活动刻画深入，展现人物内心世界
   - 情节节奏张弛有度，在适当位置设置钩子
3. **连贯性**：
   - 严格遵循前情摘要中的情节走向，不得出现矛盾
   - 角色的性格、能力、关系要与已建立的设定一致
   - 本章结尾要为下一章制造合理的期待或悬念
4. **格式**：
   - 直接从正文开始，不要写章节编号和标题
   - 不要有任何作者注释或元评论
   - 自然分段，每段适当长度"""


def write_chapter(
    client: anthropic.Anthropic,
    ctx_manager: ContextManager,
    outline: dict,
    chapter_info: dict,
    next_chapter_info: dict | None = None,
) -> str:
    """
    Write a single chapter.

    Args:
        client: Anthropic client
        ctx_manager: Current context manager state
        outline: Full novel outline
        chapter_info: The chapter to write (number, title, summary, target_words)
        next_chapter_info: The next chapter's info (for planting foreshadowing)

    Returns:
        The full text of the written chapter.
    """
    context_block = ctx_manager.build_context_block(outline)
    num = chapter_info["number"]
    title = chapter_info["title"]
    target_words = chapter_info["target_words"]
    summary = chapter_info["summary"]

    next_hint = ""
    if next_chapter_info:
        next_hint = (
            f"\n\n【下一章预告（仅供参考，为本章结尾做铺垫）】\n"
            f"下一章《{next_chapter_info['title']}》将会：{next_chapter_info['summary']}"
        )

    user_prompt = (
        f"{context_block}"
        f"\n\n{'='*50}"
        f"\n【写作任务】"
        f"\n第{num}章《{title}》"
        f"\n目标字数：{target_words} 字"
        f"\n本章剧情：{summary}"
        f"{next_hint}"
        f"\n\n请现在开始写作，直接输出正文内容，不要有任何前缀说明。"
    )

    messages = [{"role": "user", "content": user_prompt}]
    text = stream_completion(
        client,
        CHAPTER_SYSTEM,
        messages,
        max_tokens=8192,
        print_stream=True,
    )
    return text
