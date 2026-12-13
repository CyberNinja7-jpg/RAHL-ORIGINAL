import torch
import torch.nn as nn
import torch.nn.functional as F

class RahlRMSNorm(nn.Module):
    def __init__(self, dim, eps=1e-6):
        super().__init__()
        self.weight = nn.Parameter(torch.ones(dim))
        self.eps = eps

    def forward(self, x):
        norm = x.pow(2).mean(-1, keepdim=True)
        x = x * torch.rsqrt(norm + self.eps)
        return x * self.weight


def apply_rope(x, theta=10000.0):
    # x: batch, heads, sequence, head_dim
    seq_len = x.shape[-2]
    dim = x.shape[-1]

    positions = torch.arange(
        seq_len, device=x.device, dtype=torch.float32
    )

    inv_freq = 1.0 / (
        theta ** (
            torch.arange(0, dim, 2, device=x.device).float() / dim
        )
    )

    angles = torch.outer(positions, inv_freq)
    cos = angles.cos().to(x.dtype)[None, None, :, :]
    sin = angles.sin().to(x.dtype)[None, None, :, :]

    even = x[..., 0::2]
    odd = x[..., 1::2]

    rotated = torch.stack(
        (even * cos - odd * sin,
         even * sin + odd * cos),
        dim=-1
    )

    return rotated.flatten(-2)


class RahlAttention(nn.Module):
    def __init__(self, config):
        super().__init__()

        assert config.d_model % config.n_heads == 0
        assert (config.d_model // config.n_heads) % 2 == 0

        self.heads = config.n_heads
        self.head_dim = config.d_model // config.n_heads
        self.theta = config.rope_theta

        self.qkv = nn.Linear(
            config.d_model, config.d_model * 3, bias=False
        )

        self.output = nn.Linear(
            config.d_model, config.d_model, bias=False
        )

        self.dropout = config.dropout

    def forward(self, x):
        batch, seq, dim = x.shape

        qkv = self.qkv(x).view(
            batch, seq, 3, self.heads, self.head_dim
        )

        q, k, v = qkv.permute(2, 0, 3, 1, 4).unbind(0)

        q = apply_rope(q, self.theta)
        k = apply_rope(k, self.theta)

        result = F.scaled_dot_product_attention(
            q, k, v,
            is_causal=True,
            dropout_p=self.dropout if self.training else 0.0
        )

        result = result.transpose(1, 2).contiguous()
        result = result.view(batch, seq, dim)

        return self.output(result)


class RahlSwiGLU(nn.Module):
    def __init__(self, dim):
        super().__init__()
        hidden = int(dim * 8 / 3)
        hidden = ((hidden + 63) // 64) * 64

        self.gate = nn.Linear(dim, hidden, bias=False)
        self.up = nn.Linear(dim, hidden, bias=False)
        self.down = nn.Linear(hidden, dim, bias=False)

    def forward(self, x):
        return self.down(F.silu(self.gate(x)) * self.up(x))


class RahlBlock(nn.Module):
    def __init__(self, config):
        super().__init__()

        self.attention_norm = RahlRMSNorm(config.d_model)
        self.attention = RahlAttention(config)

        self.feed_norm = RahlRMSNorm(config.d_model)
        self.feed_forward = RahlSwiGLU(config.d_model)

        self.dropout = nn.Dropout(config.dropout)

    def forward(self, x):
        x = x + self.dropout(
            self.attention(self.attention_norm(x))
        )

        x = x + self.dropout(
            self.feed_forward(self.feed_norm(x))
        )

        return x
