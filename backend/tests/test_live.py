"""cost_usd: audio vs text prices per 1M tokens, thinking and tool results at the text price."""
from google.genai import types

from backend import live


def test_cost_usd(monkeypatch):
    monkeypatch.setattr(live, "PRICES", {("in", True): 3.0, ("in", False): 0.75, ("out", True): 12.0, ("out", False): 4.5})
    audio, text = types.MediaModality.AUDIO, types.MediaModality.TEXT
    usage = types.UsageMetadata(
        prompt_tokens_details=[types.ModalityTokenCount(modality=audio, token_count=1_000_000),
                               types.ModalityTokenCount(modality=text, token_count=2_000_000)],
        response_tokens_details=[types.ModalityTokenCount(modality=audio, token_count=500_000)],
        thoughts_token_count=1_000_000, tool_use_prompt_token_count=1_000_000,
    )
    assert live.cost_usd(usage) == 3.0 + 1.5 + 6.0 + 4.5 + 0.75
    assert live.cost_usd(types.UsageMetadata()) == 0
