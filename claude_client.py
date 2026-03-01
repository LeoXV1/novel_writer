"""
Claude API client wrapper with streaming support.
"""
import os
import anthropic


def get_client() -> anthropic.Anthropic:
    api_key = os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        raise EnvironmentError(
            "ANTHROPIC_API_KEY environment variable not set. "
            "Please set it before running the program."
        )
    return anthropic.Anthropic(api_key=api_key)


def stream_completion(
    client: anthropic.Anthropic,
    system: str,
    messages: list[dict],
    model: str = "claude-opus-4-6",
    max_tokens: int = 8192,
    print_stream: bool = True,
) -> str:
    """
    Stream a completion and return the full response text.
    Optionally prints chunks to stdout as they arrive.
    """
    full_text = ""
    with client.messages.stream(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=messages,
    ) as stream:
        for text in stream.text_stream:
            full_text += text
            if print_stream:
                print(text, end="", flush=True)
    if print_stream:
        print()  # newline after stream ends
    return full_text


def simple_completion(
    client: anthropic.Anthropic,
    system: str,
    messages: list[dict],
    model: str = "claude-opus-4-6",
    max_tokens: int = 4096,
) -> str:
    """
    Non-streaming completion for short internal tasks (e.g. summarization).
    """
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=messages,
    )
    return response.content[0].text
