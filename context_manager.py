"""
Context window management for multi-chapter novel generation.

Strategy:
  - Keep the last FULL_WINDOW_SIZE chapters in full text.
  - All earlier chapters are stored as compressed summaries (auto-generated).
  - A rolling "story so far" narrative is maintained as a compact story bible.
  - Character state sheet is updated after each chapter.

This ensures we never overflow the model's context window, no matter how long
the novel grows.
"""
import anthropic
from claude_client import simple_completion

# How many recent chapters to keep in full text
FULL_WINDOW_SIZE = 3

SUMMARIZE_SYSTEM = """你是一位专业的文学摘要编辑。请将下面的小说章节压缩为 150-200 字的精华摘要。
要求：
1. 保留关键情节转折、人物行动和重要对话
2. 保留角色的情感状态变化
3. 保留对后续章节有影响的伏笔和线索
4. 语言简洁，使用第三人称叙述
直接输出摘要文字，不要有任何前缀或格式标记。"""

UPDATE_STATE_SYSTEM = """你是一位小说角色状态追踪专家。请根据最新章节内容，更新角色状态表。
输出格式：
角色名：当前状态、位置、重要关系变化、未解决的冲突（每个角色一行）
直接输出状态表，不要有任何前缀。"""


class ContextManager:
    """
    Manages the story context for long-form novel generation.

    Attributes:
        full_chapters: list of (chapter_number, title, full_text) for recent chapters
        chapter_summaries: list of (chapter_number, title, summary) for older chapters
        character_state: str — current character state sheet
        story_so_far: str — rolling compressed narrative of the entire story
    """

    def __init__(self, client: anthropic.Anthropic):
        self.client = client
        self.full_chapters: list[tuple[int, str, str]] = []
        self.chapter_summaries: list[tuple[int, str, str]] = []
        self.character_state: str = ""
        self.story_so_far: str = ""

    def add_chapter(self, number: int, title: str, text: str) -> None:
        """
        Add a newly written chapter. Automatically compresses the oldest
        full chapter if the window exceeds FULL_WINDOW_SIZE.
        """
        self.full_chapters.append((number, title, text))
        if len(self.full_chapters) > FULL_WINDOW_SIZE:
            oldest = self.full_chapters.pop(0)
            summary = self._summarize_chapter(oldest[0], oldest[1], oldest[2])
            self.chapter_summaries.append((oldest[0], oldest[1], summary))
            self._update_story_so_far(oldest[0], oldest[1], summary)
        self._update_character_state(number, title, text)

    def build_context_block(self, outline: dict) -> str:
        """
        Build the context string to inject before each chapter generation call.
        This contains everything the model needs to continue the story coherently.
        """
        parts: list[str] = []

        # 1. Core story bible
        parts.append("【小说基本信息】")
        parts.append(f"标题：《{outline['title']}》")
        parts.append(f"类型：{outline['genre']}　主题：{outline['theme']}")
        parts.append(f"背景：{outline['setting']}")

        # 2. Characters
        parts.append("\n【主要角色】")
        for c in outline["characters"]:
            parts.append(f"· {c['name']}（{c['role']}）：{c['description']}")

        # 3. Rolling story-so-far (compressed older chapters)
        if self.story_so_far:
            parts.append("\n【前情摘要（已压缩）】")
            parts.append(self.story_so_far)
        elif self.chapter_summaries:
            parts.append("\n【已完成章节摘要】")
            for num, title, summary in self.chapter_summaries:
                parts.append(f"第{num}章《{title}》：{summary}")

        # 4. Character state sheet
        if self.character_state:
            parts.append("\n【当前角色状态】")
            parts.append(self.character_state)

        # 5. Recent chapters in full
        if self.full_chapters:
            parts.append("\n【最近章节原文】")
            for num, title, text in self.full_chapters:
                parts.append(f"\n--- 第{num}章《{title}》---\n{text}")

        return "\n".join(parts)

    def _summarize_chapter(self, number: int, title: str, text: str) -> str:
        """Compress a chapter to a short summary using the API."""
        print(f"  [压缩第{number}章至摘要...]", flush=True)
        messages = [
            {
                "role": "user",
                "content": f"请压缩以下第{number}章《{title}》的内容：\n\n{text}",
            }
        ]
        return simple_completion(self.client, SUMMARIZE_SYSTEM, messages, max_tokens=512)

    def _update_story_so_far(self, number: int, title: str, new_summary: str) -> None:
        """Merge a new chapter summary into the rolling story-so-far."""
        combined = self.story_so_far
        if combined:
            combined += f"\n第{number}章《{title}》：{new_summary}"
        else:
            combined = f"第{number}章《{title}》：{new_summary}"

        # If story_so_far is getting long, compress it further
        if len(combined) > 3000:
            messages = [
                {
                    "role": "user",
                    "content": (
                        "请将以下前情摘要进一步压缩，保留最关键的情节线索，"
                        f"压缩到 500 字以内：\n\n{combined}"
                    ),
                }
            ]
            compress_system = (
                "你是文学摘要专家。将长篇前情摘要压缩到 500 字以内，"
                "保留关键情节、人物关系和未解决的悬念。直接输出压缩结果。"
            )
            combined = simple_completion(
                self.client, compress_system, messages, max_tokens=768
            )
        self.story_so_far = combined

    def _update_character_state(self, number: int, title: str, text: str) -> None:
        """Update character state sheet based on the latest chapter."""
        existing = f"\n当前状态表：\n{self.character_state}" if self.character_state else ""
        messages = [
            {
                "role": "user",
                "content": (
                    f"第{number}章《{title}》内容：\n\n{text}"
                    f"{existing}\n\n请更新角色状态表。"
                ),
            }
        ]
        self.character_state = simple_completion(
            self.client, UPDATE_STATE_SYSTEM, messages, max_tokens=512
        )

    def get_stats(self) -> dict:
        full_words = sum(len(t) for _, _, t in self.full_chapters)
        summary_count = len(self.chapter_summaries)
        return {
            "full_chapters_count": len(self.full_chapters),
            "summarized_chapters_count": summary_count,
            "full_chapters_chars": full_words,
            "story_so_far_chars": len(self.story_so_far),
            "character_state_chars": len(self.character_state),
        }
