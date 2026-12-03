"""Explicit KV expansion enables efficient SDPA on the installed Turing GPUs.

PyTorch2.7's native enable_gqa path supports Flash or math, not efficient SDPA.
This keeps causal attention and the full sequence while avoiding a quadratic
float32 attention-score allocation. It changes only this process's registry.
https://docs.pytorch.org/docs/2.7/generated/torch.nn.functional.scaled_dot_product_attention.html
"""


def attention(module, query, key, value, attention_mask, dropout=0.,
              scaling=None, is_causal=None, **kwargs):
    import torch
    from torch.nn.attention import sdpa_kernel, SDPBackend
    if kwargs.get('output_attentions') or kwargs.get('head_mask') is not None:
        raise ValueError('This training attention does not return attention weights')
    if kwargs.get('sliding_window') is not None:
        raise ValueError('This training experiment requires full attention')
    if query.shape[1] % key.shape[1] or key.shape[1] != value.shape[1]:
        raise ValueError('Invalid grouped-query attention dimensions')
    repeats = query.shape[1]//key.shape[1]
    if repeats > 1:
        key = key.repeat_interleave(repeats, dim=1)
        value = value.repeat_interleave(repeats, dim=1)
    if attention_mask is not None and attention_mask.ndim == 4:
        attention_mask = attention_mask[..., :key.shape[-2]]
    if is_causal is None:
        is_causal = query.shape[-2] > 1 and attention_mask is None and getattr(module, 'is_causal', True)
    backend = SDPBackend.EFFICIENT_ATTENTION if query.is_cuda else SDPBackend.MATH
    with sdpa_kernel(backend):
        result = torch.nn.functional.scaled_dot_product_attention(
            query.contiguous(), key.contiguous(), value.contiguous(),
            attn_mask=attention_mask, dropout_p=dropout,
            is_causal=bool(is_causal), scale=scaling, enable_gqa=False)
    return result.transpose(1, 2).contiguous(), None


def install():
    from transformers.modeling_utils import ALL_ATTENTION_FUNCTIONS
    ALL_ATTENTION_FUNCTIONS.register('sdpa', attention)
