"""Completion-only Qwen3 loss for a separately versioned PyTorch experiment.

The entire prompt reaches the decoder. Checkpointed output-head chunks avoid
materializing a full prompt-by-vocabulary tensor. This module does not select
training data, launch a job, or alter the existing MLX experiments.
"""


def completion_loss(model, tokens, prompt_tokens, chunk_size=128):
    import torch
    from torch.nn import functional as F
    from torch.utils.checkpoint import checkpoint

    if tokens.ndim != 2 or tokens.shape[0] != 1:
        raise ValueError("This loss requires exactly one unpadded conversation")
    if not 1 <= prompt_tokens < tokens.shape[1] or chunk_size < 1:
        raise ValueError("Invalid prompt/completion boundary or chunk size")
    causal = model.get_base_model() if hasattr(model, "get_base_model") else model
    if causal.config.model_type != "qwen3":
        raise ValueError("Only the inspected Qwen3 architecture is supported")
    hidden = causal.model(
        input_ids=tokens[:, :-1],
        attention_mask=torch.ones_like(tokens[:, :-1]),
        use_cache=False,
        return_dict=True,
    ).last_hidden_state[:, prompt_tokens - 1:, :]
    targets = tokens[:, prompt_tokens:]
    head = causal.get_output_embeddings()

    def chunk_loss(features, labels):
        logits = head(features).float()
        return F.cross_entropy(
            logits.reshape(-1, logits.shape[-1]), labels.reshape(-1), reduction="sum"
        )

    total = None
    for start in range(0, targets.shape[1], chunk_size):
        features = hidden[:, start:start + chunk_size, :]
        labels = targets[:, start:start + chunk_size]
        value = (checkpoint(chunk_loss, features, labels, use_reentrant=False)
                 if torch.is_grad_enabled() else chunk_loss(features, labels))
        total = value if total is None else total + value
    return total / targets.numel()
