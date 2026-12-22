"""Standalone inference for MiniMax-H3 latent upscalers:

- LBH-123-AI 3D_Conv_v1 (BF16)
- TaoMate-RefVSR upsampler (LBH 3D + 512-ch spatial_residual depthwise/pointwise, FP32/BF16)
- LBH-123-AI 2D_Conv_v1 (Conv2d + TemporalConv + dual-scale + sharpness tier 1..6)

The 3D architecture follows Minimax H3 Latent Upscaler (MIT). See LBH-LICENSE.txt.
"""

from pathlib import Path
import re

import torch
from torch import nn
from torch.nn import functional as F
from safetensors.torch import load_file

MEAN = (
    0.85809034, -0.96065915, 1.06616402, -0.50903255, -0.27275819, -1.36754143,
    -0.25532550, -0.26907554, -0.53768408, -0.04640973, 0.66573703, 0.19690128,
    -0.54606080, -0.40353420, -0.23683025, 0.25928453, -0.30133945, 0.21134199,
    -1.12068486, 0.35819334, -0.04225144, 0.26048300, 0.22864093, 0.70560318,
)
STD = (
    1.22237742, 1.27672637, 1.68317747, 1.75494552, 1.56362164, 2.19414353,
    0.96531379, 1.05698860, 0.84194893, 0.77299529, 1.89559376, 0.94684184,
    0.79968095, 0.44988900, 0.71973997, 0.69362932, 2.96109509, 2.76941991,
    3.04961848, 2.10880542, 3.27622628, 3.16273570, 2.28168130, 2.61278439,
)


def detect_arch(state: dict[str, torch.Tensor]) -> str:
    """Classify checkpoint architecture from state_dict keys."""
    if any(k.startswith("resizer.") for k in state):
        return "2d_conv_v1"
    if any(k.startswith("spatial_residual.") for k in state):
        return "taomate_refvsr_3d"
    return "3d_conv_v1"


class SpatialTemporalBlock(nn.Module):
    def __init__(self, channels: int):
        super().__init__()
        self.in_layers = nn.Sequential(nn.GroupNorm(32, channels), nn.SiLU(),
                                       nn.Conv3d(channels, channels, 3, padding=1))
        self.emb_layers = nn.Sequential(nn.SiLU(), nn.Linear(64, 2 * channels))
        self.out_norm = nn.GroupNorm(32, channels)
        self.out_layers = nn.Sequential(nn.SiLU(), nn.Identity(), nn.Conv3d(channels, channels, 3, padding=1))

    def forward(self, x: torch.Tensor, embedding: torch.Tensor) -> torch.Tensor:
        residual = self.in_layers(x)
        scale, shift = self.emb_layers(embedding).view(1, -1, 1, 1, 1).chunk(2, dim=1)
        return x + self.out_layers(self.out_norm(residual) * (1 + scale) + shift)


class TemporalBlock(nn.Module):
    def __init__(self, channels: int, kernel: int):
        super().__init__()
        self.norm = nn.GroupNorm(32, channels)
        self.dwconv = nn.Conv3d(channels, channels, (kernel, 1, 1), padding=(kernel // 2, 0, 0), groups=channels)
        self.pwconv = nn.Conv3d(channels, channels, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.pwconv(self.dwconv(F.silu(self.norm(x))))


class SpatialResidual(nn.Module):
    """TaoMate-RefVSR post-interpolate 3x3 depthwise SiLU + 1x1 pointwise residual."""

    def __init__(self, channels: int):
        super().__init__()
        self.depthwise = nn.Conv3d(channels, channels, (1, 3, 3), padding=(0, 1, 1), groups=channels)
        self.pointwise = nn.Conv3d(channels, channels, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        return x + self.pointwise(F.silu(self.depthwise(x)))


class LatentResizer(nn.Module):
    def __init__(self, state: dict[str, torch.Tensor]):
        super().__init__()
        channels = state["conv_in.weight"].shape[0]
        self.conv_in = nn.Conv3d(24, channels, 3, padding=1)
        self.embed = nn.Sequential(nn.Linear(1, 64), nn.SiLU(), nn.Linear(64, 64))
        self.in_blocks = self.blocks(state, "in_blocks", channels)
        self.out_blocks = self.blocks(state, "out_blocks", channels)
        self.has_spatial_residual = any(k.startswith("spatial_residual.") for k in state)
        self.spatial_residual = SpatialResidual(channels) if self.has_spatial_residual else None
        self.norm_out = nn.GroupNorm(32, channels)
        self.conv_out = nn.Conv3d(channels, 24, 3, padding=1)

    @staticmethod
    def blocks(state: dict[str, torch.Tensor], prefix: str, channels: int) -> nn.ModuleList:
        indices = sorted({int(key.split(".")[1]) for key in state if key.startswith(prefix + ".")})
        blocks = nn.ModuleList()
        for index in indices:
            weight = state.get(f"{prefix}.{index}.dwconv.weight")
            blocks.append(TemporalBlock(channels, weight.shape[2]) if weight is not None
                          else SpatialTemporalBlock(channels))
        return blocks

    @staticmethod
    def apply_blocks(blocks: nn.ModuleList, x: torch.Tensor, embedding: torch.Tensor) -> torch.Tensor:
        for block in blocks:
            x = block(x, embedding) if isinstance(block, SpatialTemporalBlock) else block(x)
        return x

    def _forward_slice(self, x: torch.Tensor, height: int, width: int, embedding: torch.Tensor) -> torch.Tensor:
        x = self.apply_blocks(self.in_blocks, self.conv_in(x), embedding)
        x = F.interpolate(x, size=(x.shape[2], height, width), mode="trilinear", align_corners=False)
        if self.spatial_residual is not None:
            x = self.spatial_residual(x)
        x = self.apply_blocks(self.out_blocks, x, embedding)
        return self.conv_out(F.silu(self.norm_out(x)))

    def forward(self, x: torch.Tensor, height: int, width: int,
                chunk_frames: int = 16, overlap: int = 6) -> torch.Tensor:
        if self.has_spatial_residual:
            scale = ((height * width) / float(x.shape[-2] * x.shape[-1])) ** 0.5
        else:
            scale = (height / x.shape[-2] + width / x.shape[-1]) / 2
        embedding = self.embed(x.new_tensor([[scale - 1]]))
        b, _, t, _, _ = x.shape
        # Guard VRAM on long FP32 clips (e.g. 362f/t=107 at 2688x1152) using overlapping temporal slabs
        # matching C++ tela's SLAB16 streaming strategy.
        max_direct = 24 if (x.dtype == torch.float32 and height * width >= 70 * 140) else 48
        if t <= max_direct:
            return self._forward_slice(x, height, width, embedding)
        out_full = torch.empty((b, 24, t, height, width), device="cpu", dtype=torch.float32)
        for seg_start in range(0, t, chunk_frames):
            seg_end = min(t, seg_start + chunk_frames)
            lo = max(0, seg_start - overlap)
            hi = min(t, seg_end + overlap)
            seg_out = self._forward_slice(x[:, :, lo:hi].contiguous(), height, width, embedding)
            s0 = seg_start - lo
            out_full[:, :, seg_start:seg_end] = seg_out[:, :, s0:s0 + (seg_end - seg_start)].float().cpu()
            del seg_out
            if x.is_cuda:
                torch.cuda.empty_cache()
        return out_full


def _gn2d(channels: int) -> nn.GroupNorm:
    return nn.GroupNorm(32 if channels >= 32 else channels, channels)


class FourierScaleEmbedding2D(nn.Module):
    """Exact match to LBH-123-AI `2D_Conv_v1` EnhancedScaleEmbedding (fp32 trig, no pi)."""

    def __init__(self, embed_dim: int, num_frequencies: int = 16, tier_dim: int = 0):
        super().__init__()
        self.num_frequencies = int(num_frequencies)
        self.tier_dim = int(tier_dim)
        self.linear = nn.Sequential(
            nn.Linear(4 * self.num_frequencies + self.tier_dim, embed_dim),
            nn.SiLU(),
            nn.Linear(embed_dim, embed_dim),
        )

    def forward(self, scale_h: float, scale_w: float, tier: float | None = None) -> torch.Tensor:
        dev = self.linear[0].weight.device
        sh = torch.tensor([float(scale_h)], device=dev, dtype=torch.float32)
        sw = torch.tensor([float(scale_w)], device=dev, dtype=torch.float32)
        freqs = 2.0 ** torch.arange(self.num_frequencies, device=dev, dtype=torch.float32)
        parts = [
            torch.sin(sh[:, None] * freqs[None, :]),
            torch.cos(sh[:, None] * freqs[None, :]),
            torch.sin(sw[:, None] * freqs[None, :]),
            torch.cos(sw[:, None] * freqs[None, :]),
        ]
        if self.tier_dim > 0:
            t_val = 1.0 if tier is None else float(tier)
            t = torch.tensor([t_val - 1.0], device=dev, dtype=torch.float32)
            parts.extend([
                torch.sin(t[:, None] * freqs[None, :]),
                torch.cos(t[:, None] * freqs[None, :]),
            ])
        emb = torch.cat(parts, dim=1).to(self.linear[0].weight.dtype)
        return self.linear(emb)


class ResBlockEmb2D(nn.Module):
    def __init__(self, channels: int, emb_channels: int):
        super().__init__()
        self.in_layers = nn.Sequential(
            _gn2d(channels), nn.SiLU(), nn.Conv2d(channels, channels, 3, padding=1),
        )
        self.emb_layers = nn.Sequential(nn.SiLU(), nn.Linear(emb_channels, 2 * channels))
        self.out_norm = _gn2d(channels)
        self.out_layers = nn.Sequential(
            nn.SiLU(), nn.Identity(), nn.Conv2d(channels, channels, 3, padding=1),
        )

    def forward(self, x: torch.Tensor, emb: torch.Tensor) -> torch.Tensor:
        h = self.in_layers(x)
        scale, shift = self.emb_layers(emb).to(h.dtype).unsqueeze(-1).unsqueeze(-1).chunk(2, dim=1)
        return x + self.out_layers(self.out_norm(h) * (1 + scale) + shift)


class TemporalConv2D(nn.Module):
    def __init__(self, channels: int, kernel: int = 5):
        super().__init__()
        self.norm = _gn2d(channels)
        self.dwconv = nn.Conv3d(channels, channels, (kernel, 1, 1), padding=(kernel // 2, 0, 0), groups=channels)
        self.pwconv = nn.Conv3d(channels, channels, 1)

    def forward(self, x: torch.Tensor) -> torch.Tensor:
        b, c, t, h, w = x.shape
        n = self.norm(x.permute(0, 2, 1, 3, 4).reshape(b * t, c, h, w))
        n = n.reshape(b, t, c, h, w).permute(0, 2, 1, 3, 4)
        return x + self.pwconv(self.dwconv(F.silu(n)))


class LatentResizer2DInner(nn.Module):
    def __init__(self, in_channels: int, channels: int, in_blocks: int, out_blocks: int,
                 embed_dim: int, num_frequencies: int, tier_dim: int):
        super().__init__()
        self.embed = FourierScaleEmbedding2D(embed_dim, num_frequencies=num_frequencies, tier_dim=tier_dim)
        self.conv_in = nn.Conv2d(in_channels, channels, 3, padding=1)
        self.in_blocks = nn.ModuleList(ResBlockEmb2D(channels, embed_dim) for _ in range(in_blocks))
        self.out_blocks = nn.ModuleList(ResBlockEmb2D(channels, embed_dim) for _ in range(out_blocks))
        self.norm_out = _gn2d(channels)
        self.conv_out = nn.Conv2d(channels, in_channels, 3, padding=1)


class VideoLatentResizer2D(nn.Module):
    """Exact match to LBH-123-AI `minimax_h3_latent_upscaler_2d_conv_v1` (no global skip, bilinear mid)."""

    def __init__(self, state: dict[str, torch.Tensor], temporal_every: int = 2):
        super().__init__()
        conv_in_w = state["resizer.conv_in.weight"]
        channels = int(conv_in_w.shape[0])
        in_channels = int(state["resizer.conv_out.weight"].shape[0])
        if int(conv_in_w.shape[1]) != in_channels:
            raise ValueError(f"Unsupported 2D upscaler with coord/extra channels: {tuple(conv_in_w.shape)}")
        in_ids = {int(m.group(1)) for k in state if (m := re.match(r"resizer\.in_blocks\.(\d+)\.", k))}
        out_ids = {int(m.group(1)) for k in state if (m := re.match(r"resizer\.out_blocks\.(\d+)\.", k))}
        in_blocks = max(in_ids) + 1
        out_blocks = max(out_ids) + 1
        emb_w = state["resizer.embed.linear.0.weight"]
        embed_dim = int(emb_w.shape[0])
        in_dim = int(emb_w.shape[1])
        if in_dim == 96:
            num_freq, tier_dim = 16, 32
        else:
            num_freq, tier_dim = in_dim // 4, 0
        tk = int(state["temporal_blocks.0.dwconv.weight"].shape[2])
        self.temporal_every = temporal_every
        self.resizer = LatentResizer2DInner(
            in_channels=in_channels, channels=channels, in_blocks=in_blocks, out_blocks=out_blocks,
            embed_dim=embed_dim, num_frequencies=num_freq, tier_dim=tier_dim,
        )
        self.temporal_blocks = nn.ModuleList([TemporalConv2D(channels, tk), TemporalConv2D(channels, tk)])

    def _forward_full(self, x: torch.Tensor, height: int, width: int, tier: float | None) -> torch.Tensor:
        b, c, t, h, w = x.shape
        if h == height and w == width:
            return x
        x_flat = x.permute(0, 2, 1, 3, 4).reshape(b * t, c, h, w)
        emb = self.resizer.embed(height / float(h), width / float(w), tier=tier).expand(b * t, -1)
        out = self.resizer.conv_in(x_flat)
        for i, block in enumerate(self.resizer.in_blocks):
            out = block(out, emb)
            if i % self.temporal_every == 0:
                o3 = out.reshape(b, t, out.shape[1], h, w).permute(0, 2, 1, 3, 4)
                o3 = self.temporal_blocks[0](o3)
                out = o3.permute(0, 2, 1, 3, 4).reshape(b * t, o3.shape[1], h, w)
        out = F.interpolate(out, size=(height, width), mode="bilinear")
        for i, block in enumerate(self.resizer.out_blocks):
            out = block(out, emb)
            if i % self.temporal_every == 0:
                o3 = out.reshape(b, t, out.shape[1], height, width).permute(0, 2, 1, 3, 4)
                o3 = self.temporal_blocks[1](o3)
                out = o3.permute(0, 2, 1, 3, 4).reshape(b * t, o3.shape[1], height, width)
        out = self.resizer.conv_out(F.silu(self.resizer.norm_out(out)))
        return out.reshape(b, t, c, height, width).permute(0, 2, 1, 3, 4)

    def forward(self, x: torch.Tensor, height: int, width: int,
                tier: float | None = 1.0, chunk_frames: int = 32) -> torch.Tensor:
        b, c, t, _, _ = x.shape
        if t <= chunk_frames:
            return self._forward_full(x, height, width, tier=tier)
        tk = int(self.temporal_blocks[0].dwconv.weight.shape[2])
        radius = max(tk // 2, 1)
        n_temp = sum(1 for i in range(len(self.resizer.in_blocks)) if i % self.temporal_every == 0)
        n_temp += sum(1 for i in range(len(self.resizer.out_blocks)) if i % self.temporal_every == 0)
        overlap = radius * max(n_temp, 1)
        out_full = torch.empty((b, c, t, height, width), device=x.device, dtype=x.dtype)
        for seg_start in range(0, t, chunk_frames):
            seg_end = min(t, seg_start + chunk_frames)
            lo = max(0, seg_start - overlap)
            hi = min(t, seg_end + overlap)
            seg_out = self._forward_full(x[:, :, lo:hi].contiguous(), height, width, tier=tier)
            s0 = seg_start - lo
            out_full[:, :, seg_start:seg_end] = seg_out[:, :, s0:s0 + (seg_end - seg_start)]
            del seg_out
        return out_full


def _build_model(state: dict[str, torch.Tensor]) -> tuple[nn.Module, str, torch.dtype]:
    arch = detect_arch(state)
    with torch.device("meta"):
        model: nn.Module = VideoLatentResizer2D(state) if arch == "2d_conv_v1" else LatentResizer(state)
    model.load_state_dict(state, assign=True, strict=True)
    if arch == "taomate_refvsr_3d":
        run_dtype = torch.float32
    elif arch == "2d_conv_v1":
        run_dtype = torch.bfloat16 if any(v.dtype == torch.bfloat16 for v in state.values()) else torch.float16
    else:
        run_dtype = torch.bfloat16
    return model, arch, run_dtype


@torch.inference_mode()
def upscale(
    latent: torch.Tensor,
    width: int,
    height: int,
    checkpoint: Path,
    *,
    tier: int = 2,
    device: str | None = None,
) -> torch.Tensor:
    if latent.ndim != 5 or latent.shape[0:2] != (1, 24):
        raise ValueError(f"Expected [1,24,T,H,W] H3 latent, got {tuple(latent.shape)}")
    use_cuda = (device == "cuda") if device is not None else torch.cuda.is_available()
    if device == "cuda" and not torch.cuda.is_available():
        raise RuntimeError("The latent upscaler requires PyTorch with CUDA")
    target_device = torch.device("cuda" if use_cuda else "cpu")
    state = load_file(str(checkpoint), device="cpu")
    model, arch, run_dtype = _build_model(state)
    if not use_cuda:
        run_dtype = torch.float32
    model = model.to(device=target_device, dtype=run_dtype).eval()
    native = latent.to(device=target_device, dtype=run_dtype)
    mean = native.new_tensor(MEAN).view(1, 24, 1, 1, 1)
    std = native.new_tensor(STD).view(1, 24, 1, 1, 1)
    normed = (native - mean) / std
    if arch == "2d_conv_v1":
        if not (1 <= int(tier) <= 6):
            raise ValueError(f"2D_Conv_v1 --upscaler-tier must be in 1..6, got {tier}")
        output = model(normed, height // 16, width // 16, tier=float(tier))
    else:
        output = model(normed, height // 16, width // 16)
    if output.device != mean.device:
        mean = mean.to(device=output.device, dtype=output.dtype)
        std = std.to(device=output.device, dtype=output.dtype)
    return (output * std + mean)[0].float().cpu().contiguous()
