"""Deterministic token windows with exact source text and Unicode-safe boundaries."""
from functools import lru_cache
import tiktoken
from app.schemas.library import Chunk


@lru_cache
def tokenizer():
    return tiktoken.get_encoding("cl100k_base")


def chunks(segments, size, overlap, max_chunks=2000):
    if not 0 <= overlap < size:
        raise ValueError("Invalid chunk overlap")
    encoding = tokenizer()
    result = []
    for segment in segments:
        tokens = encoding.encode(segment.text, disallowed_special=())
        parts = [encoding.decode_single_token_bytes(t) for t in tokens]
        offsets = [0]
        for part in parts:
            offsets.append(offsets[-1] + len(part))
        raw = segment.text.encode("utf-8")
        char_offsets = {0: 0}
        byte_offset = 0
        for index, char in enumerate(segment.text):
            byte_offset += len(char.encode("utf-8"))
            char_offsets[byte_offset] = index + 1
        start = 0
        while start < len(tokens):
            end = min(start + size, len(tokens))
            while end > start and offsets[end] not in char_offsets:
                end -= 1
            if end == start:
                raise ValueError("Chunk size cannot preserve Unicode")
            text = raw[offsets[start]:offsets[end]].decode("utf-8")
            result.append(Chunk(ordinal=len(result)+1, segment_key=segment.key, location=segment.location,
                page=segment.page, start_char=char_offsets[offsets[start]], end_char=char_offsets[offsets[end]],
                token_count=end-start, text=text))
            if len(result) > max_chunks:
                raise ValueError("Chunk limit")
            if end == len(tokens):
                break
            following = max(start+1, end-overlap)
            while following < end and offsets[following] not in char_offsets:
                following += 1
            start = following
    return result
