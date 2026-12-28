"""Makes tests/models/tiny.gguf: a model with random weights that writes nonsense, but loads and answers like a real one.
The browser test uses it to try the download, the loading and the answering without fetching half a gigabyte.

    pip install gguf && python tools/tiny_model.py
"""
from pathlib import Path

import gguf
import numpy as np

SIZE, HEADS, INNER = 32, 4, 64
OUT = Path(__file__).resolve().parent.parent / "tests" / "models" / "tiny.gguf"

# One token for each byte, written the way GPT-2 writes bytes, and three special ones.
plain = [*range(33, 127), *range(161, 173), *range(174, 256)]
letters, extra = {b: chr(b) for b in plain}, 256
for b in range(256):
    if b not in letters:
        letters[b], extra = chr(extra), extra + 1
tokens = [letters[b] for b in range(256)] + ["<|start|>", "<|end|>", "<|pad|>"]
kinds = [gguf.TokenType.NORMAL] * 256 + [gguf.TokenType.CONTROL] * 3

w = gguf.GGUFWriter(OUT, "llama")
w.add_name("tiny")
w.add_context_length(8192)
w.add_embedding_length(SIZE)
w.add_block_count(1)
w.add_feed_forward_length(INNER)
w.add_head_count(HEADS)
w.add_head_count_kv(HEADS)
w.add_rope_dimension_count(SIZE // HEADS)
w.add_layer_norm_rms_eps(1e-5)
w.add_vocab_size(len(tokens))
w.add_tokenizer_model("gpt2")
w.add_tokenizer_pre("default")
w.add_token_list(tokens)
w.add_token_types(kinds)
w.add_token_merges(["a b"])
w.add_bos_token_id(256)
w.add_eos_token_id(257)
w.add_pad_token_id(258)
w.add_chat_template("{% for m in messages %}<|start|>{{ m.role }}\n{{ m.content }}<|end|>\n{% endfor %}{% if add_generation_prompt %}<|start|>assistant\n{% endif %}")

random = np.random.default_rng(1)


def some(*shape):
    return (random.standard_normal(shape) * 0.1).astype(np.float32)


w.add_tensor("token_embd.weight", some(len(tokens), SIZE))
w.add_tensor("output_norm.weight", np.ones(SIZE, np.float32))
w.add_tensor("output.weight", some(len(tokens), SIZE))
for name in ("attn_norm", "ffn_norm"):
    w.add_tensor(f"blk.0.{name}.weight", np.ones(SIZE, np.float32))
for name in ("attn_q", "attn_k", "attn_v", "attn_output"):
    w.add_tensor(f"blk.0.{name}.weight", some(SIZE, SIZE))
for name, shape in (("ffn_gate", (INNER, SIZE)), ("ffn_up", (INNER, SIZE)), ("ffn_down", (SIZE, INNER))):
    w.add_tensor(f"blk.0.{name}.weight", some(*shape))
w.write_header_to_file()
w.write_kv_data_to_file()
w.write_tensors_to_file()
w.close()
print(OUT, OUT.stat().st_size, "bytes")
