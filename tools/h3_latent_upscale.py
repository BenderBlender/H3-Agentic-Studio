"""Standalone inference for the released LBH-123-AI H3 3D latent upscaler.

The architecture follows Minimax H3 Latent Upscaler (MIT). See LBH-LICENSE.txt.
"""

from pathlib import Path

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


class LatentResizer(nn.Module):
    def __init__(self, state: dict[str, torch.Tensor]):
        super().__init__()
        channels = state["conv_in.weight"].shape[0]
        self.conv_in = nn.Conv3d(24, channels, 3, padding=1)
        self.embed = nn.Sequential(nn.Linear(1, 64), nn.SiLU(), nn.Linear(64, 64))
        self.in_blocks = self.blocks(state, "in_blocks", channels)
        self.out_blocks = self.blocks(state, "out_blocks", channels)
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

    def forward(self, x: torch.Tensor, height: int, width: int) -> torch.Tensor:
        scale = (height / x.shape[-2] + width / x.shape[-1]) / 2
        embedding = self.embed(x.new_tensor([[scale - 1]]))
        x = self.apply_blocks(self.in_blocks, self.conv_in(x), embedding)
        x = F.interpolate(x, size=(x.shape[2], height, width), mode="trilinear", align_corners=False)
        x = self.apply_blocks(self.out_blocks, x, embedding)
        return self.conv_out(F.silu(self.norm_out(x)))


@torch.inference_mode()
def upscale(latent: torch.Tensor, width: int, height: int, checkpoint: Path) -> torch.Tensor:
    if latent.ndim != 5 or latent.shape[0:2] != (1, 24):
        raise ValueError(f"Expected [1,24,T,H,W] H3 latent, got {tuple(latent.shape)}")
    if not torch.cuda.is_available():
        raise RuntimeError("The 3D latent upscaler requires PyTorch with CUDA")
    state = load_file(str(checkpoint))
    with torch.device("meta"):
        model = LatentResizer(state)
    model.load_state_dict(state, assign=True, strict=True)
    model = model.to(device="cuda", dtype=torch.bfloat16).eval()
    native = latent.to(device="cuda", dtype=torch.bfloat16)
    # The released NVIDIA adapter applies the LBH normalization to the native latent,
    # then undoes that normalization on the upscaler's prediction.
    mean = native.new_tensor(MEAN).view(1, 24, 1, 1, 1)
    std = native.new_tensor(STD).view(1, 24, 1, 1, 1)
    output = model((native - mean) / std, height // 16, width // 16)
    return (output * std + mean)[0].float().cpu().contiguous()
