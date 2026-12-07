"""Qwen model-card inference: last-token pooling and yes/no reranker logits.

Models load once. CPU/MPS float32 avoids CUDA-only dependencies. No remote code,
text generation, tools, external tracing or document-content logging.
"""
import torch
import torch.nn.functional as F
from transformers import AutoModel, AutoModelForCausalLM, AutoTokenizer


class InputTooLong(ValueError):
    pass


class QwenEngine:
    def __init__(self, settings):
        self.settings = settings
        available = torch.backends.mps.is_available()
        if settings.local_model_device == "mps" and not available:
            raise RuntimeError("Requested MPS device is unavailable")
        self.device = "mps" if settings.local_model_device == "mps" or (
            settings.local_model_device == "auto" and available) else "cpu"
        self.embedding_tokenizer = AutoTokenizer.from_pretrained(
            settings.embedding_model, padding_side="left", trust_remote_code=False)
        self.embedding = AutoModel.from_pretrained(
            settings.embedding_model, torch_dtype=torch.float32, trust_remote_code=False,
            attn_implementation="eager").to(self.device).eval()
        self.rerank_tokenizer = AutoTokenizer.from_pretrained(
            settings.rerank_model, padding_side="left", trust_remote_code=False)
        self.reranker = AutoModelForCausalLM.from_pretrained(
            settings.rerank_model, torch_dtype=torch.float32, trust_remote_code=False,
            attn_implementation="eager").to(self.device).eval()
        self.no_id = self.rerank_tokenizer.convert_tokens_to_ids("no")
        self.yes_id = self.rerank_tokenizer.convert_tokens_to_ids("yes")

    def inputs(self, tokenizer, texts):
        encoded = tokenizer(texts, padding=True, truncation=False, return_tensors="pt")
        if encoded.input_ids.shape[1] > self.settings.local_model_max_tokens:
            raise InputTooLong("Model token limit exceeded; input was not truncated")
        count = int(encoded.attention_mask.sum().item())
        return encoded.to(self.device), count

    @torch.inference_mode()
    def embed(self, texts, input_type):
        if input_type == "query":
            texts = [f"Instruct: {self.settings.local_model_query_instruction}\nQuery:{text}" for text in texts]
        vectors, token_count = [], 0
        for start in range(0, len(texts), self.settings.local_model_batch_size):
            batch, count = self.inputs(self.embedding_tokenizer, texts[start:start+self.settings.local_model_batch_size])
            hidden = self.embedding(**batch).last_hidden_state[:, -1]
            if self.settings.embedding_dimensions > hidden.shape[1]:
                raise RuntimeError("Configured dimensions exceed model output")
            # Matryoshka dimensions: truncate first, then L2-normalise.
            vector = F.normalize(hidden[:, :self.settings.embedding_dimensions], p=2, dim=1)
            vectors.extend(vector.cpu().tolist())
            token_count += count
        return {"model": self.settings.embedding_model, "dimensions": self.settings.embedding_dimensions,
                "vectors": vectors, "input_tokens": token_count, "total_tokens": token_count}

    @torch.inference_mode()
    def rank(self, query, passages):
        prefix = ("<|im_start|>system\nJudge whether the Document meets the requirements based on the Query "
                  "and the Instruct provided. Note that the answer can only be \"yes\" or \"no\"."
                  "<|im_end|>\n<|im_start|>user\n")
        suffix = "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
        scores = []
        # One pair per forward pass prevents a batch of long passages exhausting 16 GB RAM.
        for passage in passages:
            text = (f"{prefix}<Instruct>: {self.settings.local_model_query_instruction}"
                    f"\n<Query>: {query}\n<Document>: {passage}{suffix}")
            batch, _ = self.inputs(self.rerank_tokenizer, [text])
            logits = self.reranker(**batch, logits_to_keep=1).logits[:, -1, [self.no_id, self.yes_id]]
            score = logits.float().softmax(dim=-1)[0, 1].item()
            scores.append(score)
        order = sorted(range(len(scores)), key=lambda index: (-scores[index], index))
        return {"model": self.settings.rerank_model, "order": order}
