"""Pure-PyTorch MiniMax-H3 temporal latent upscaler (HyRo34 De-Smear V1/V2/V3).

Extracted from HyRo34 `Minimax-H3-Temporal-Latent-Upscaler` (commit 6776c5b) `temporal_checkpoint.py`
and rewritten without ComfyUI (`comfy.*`): the slabbed channels-last kernels (`slabs`, `clip_stats`,
`norm_silu`, `conv3d_cl`) are replaced by their mathematically equivalent full-tensor PyTorch ops, and
the base `MiniMaxH3LatentUpscaler` 3D architecture follows the MIT Minimax H3 Latent Upscaler
(see `tools/h3_latent_upscale.py`, LBH-LICENSE).

License / attribution:
  * Node / architecture code: HyRo34 (https://github.com/HyRo34/Minimax-H3-Temporal-Latent-Upscaler),
    base 3D upscaler MIT (LBH-123-AI / Minimax H3 Latent Upscaler).
  * Base weights `minimax_h3_temporal_upscaler_4x_desmear_v3_bf16.safetensors` (and V1/V2): George0667,
    CC BY-NC 4.0 (non-commercial use only).
"""
from __future__ import annotations

import math

import torch
from torch import nn
from torch.nn import functional as F
from safetensors import safe_open
from safetensors.torch import load_file

# MiniMax-H3 video VAE latent statistics (identical to `latents_mean/std` stored in the video VAE).
LATENTS_MEAN = (
    0.858090341091156, -0.9606591463088989, 1.0661640167236328, -0.5090325474739075,
    -0.2727581858634949, -1.3675414323806763, -0.2553254961967468, -0.26907554268836975,
    -0.5376840829849243, -0.0464097298681736, 0.6657370328903198, 0.19690127670764923,
    -0.5460608005523682, -0.4035342037677765, -0.23683024942874908, 0.25928452610969543,
    -0.30133944749832153, 0.211341992020607, -1.1206848621368408, 0.3581933379173279,
    -0.04225143790245056, 0.2604829967021942, 0.22864092886447906, 0.7056031823158264,
)
LATENTS_STD = (
    1.2223774194717407, 1.2767263650894165, 1.68317747116088865, 1.7549455165863037,
    1.5636216402053833, 2.194143533706665, 0.96531379222869875, 1.05698859691619875,
    0.841948926448822, 0.7729952931404114, 1.8955937623977661, 0.946841835975647,
    0.7996809482574463, 0.44988900423049925, 0.7197399735450745, 0.69362932443618775,
    2.961095094680786, 2.7694199085235595, 3.0496184825897215, 2.1088054180145265,
    3.276226282119751, 3.1627357006073, 2.28168129920959475, 2.6127843856811525,
)


# ------------------------------------------------------------------ helpers
def gn32(x: torch.Tensor, norm: nn.GroupNorm) -> torch.Tensor:
    """GroupNorm evaluated in fp32 (original `_fp32_group_norm` / `clip_stats` fp32 statistics)."""
    w = norm.weight.float() if norm.weight is not None else None
    b = norm.bias.float() if norm.bias is not None else None
    return F.group_norm(x.float(), norm.num_groups, w, b, norm.eps).to(x.dtype)


def film(emb_proj: nn.Linear, emb: torch.Tensor, dtype) -> tuple[torch.Tensor, torch.Tensor]:
    """`_film_mod`: emb [1,64] -> per-channel, emb [T,64] -> per-channel-per-token scale/shift."""
    out = emb_proj(F.silu(emb))
    if out.shape[0] == 1:
        scale, shift = out.view(1, -1, 1, 1, 1).chunk(2, dim=1)
    else:
        scale, shift = out.transpose(0, 1).contiguous().view(1, -1, out.shape[0], 1, 1).chunk(2, dim=1)
    return scale.to(dtype), shift.to(dtype)


def bracket(source_times, target_times):
    src = torch.as_tensor(source_times, dtype=torch.float64)
    dst = torch.as_tensor(target_times, dtype=torch.float64).clamp(src[0], src[-1])
    hi = torch.searchsorted(src, dst, right=True).clamp(1, src.numel() - 1)
    lo = hi - 1
    return src, dst, lo, hi


def in_phase_features(t_in: int, device, dtype) -> torch.Tensor:
    idx = torch.arange(t_in, device=device)
    mod5 = idx % 5
    oh = F.one_hot(mod5, 5).float()
    single = (mod5 == 0).float()[:, None]
    ang = (2.0 * math.pi / 5.0) * mod5.float()[:, None]
    return torch.cat((oh, single, torch.sin(ang), torch.cos(ang)), dim=1).to(dtype)


def out_phase_features(source_times, target_times, device, dtype) -> torch.Tensor:
    src, dst, lo, hi = bracket(source_times, target_times)
    span = (src[hi] - src[lo]).clamp_min(1e-6)
    frac = ((dst - src[lo]) / span).float()[:, None]
    span_norm = (span / 4.0).float()[:, None]
    out_idx = torch.arange(dst.numel())
    out_oh = F.one_hot(out_idx % 5, 5).float()
    lo_oh = F.one_hot(lo % 5, 5).float()
    pos = torch.remainder(dst, 17.0).float()[:, None]
    harm = []
    for k in (1.0, 2.0, 4.0):
        a = (2.0 * math.pi * k / 17.0) * pos
        harm += [torch.sin(a), torch.cos(a)]
    sub4 = torch.remainder(pos - 1.0, 4.0) / 4.0
    ang = 2.0 * math.pi * sub4
    feats = torch.cat((out_oh, lo_oh, frac, span_norm, *harm, sub4, torch.sin(ang), torch.cos(ang)), dim=1)
    return feats.to(device=device, dtype=dtype)


def resample_temporal(features: torch.Tensor, source_times, target_times) -> torch.Tensor:
    src, dst, lo, hi = bracket(source_times, target_times)
    frac = ((dst - src[lo]) / (src[hi] - src[lo])).to(device=features.device, dtype=features.dtype)
    lo, hi = lo.to(features.device), hi.to(features.device)
    return features.index_select(2, lo).lerp(features.index_select(2, hi), frac.view(1, 1, -1, 1, 1))


# ------------------------------------------------------------------ base blocks (MIT 3D upscaler)
class ResBlockEmb3D(nn.Module):
    def __init__(self, ch: int, emb_dim: int = 64):
        super().__init__()
        self.in_layers = nn.Sequential(nn.GroupNorm(32, ch), nn.SiLU(), nn.Conv3d(ch, ch, 3, padding=1))
        self.emb_layers = nn.Sequential(nn.SiLU(), nn.Linear(emb_dim, 2 * ch))
        self.out_norm = nn.GroupNorm(32, ch)
        self.out_layers = nn.Sequential(nn.SiLU(), nn.Identity(), nn.Conv3d(ch, ch, 3, padding=1))

    def forward(self, x, emb, lora_in=None, lora_out=None):
        ns = F.silu(gn32(x, self.in_layers[0]))
        h = self.in_layers[2](ns)
        if lora_in is not None:
            h = h + lora_in(ns)
        out = self.emb_layers[1](F.silu(emb))  # [N, 2C]
        if out.shape[0] == 1:
            scale, shift = out.view(1, -1, 1, 1, 1).chunk(2, dim=1)
        else:
            scale, shift = out.transpose(0, 1).contiguous().view(1, -1, out.shape[0], 1, 1).chunk(2, dim=1)
        mod = F.silu(gn32(h, self.out_norm).float() * (1.0 + scale.float()) + shift.float()).to(h.dtype)
        y = self.out_layers[2](mod)
        if lora_out is not None:
            y = y + lora_out(mod)
        return x + y


class TemporalDWBlock(nn.Module):
    def __init__(self, ch: int, kernel: int):
        super().__init__()
        self.norm = nn.GroupNorm(32, ch)
        self.dwconv = nn.Conv3d(ch, ch, (kernel, 1, 1), padding=(kernel // 2, 0, 0), groups=ch)
        self.pwconv = nn.Conv3d(ch, ch, 1)

    def forward(self, x, emb=None, lora_in=None, lora_out=None):
        return x + self.pwconv(self.dwconv(F.silu(gn32(x, self.norm))))


# ------------------------------------------------------------------ HyRo34 temporal modules
class MotionWarpTemporalResampler(nn.Module):
    def __init__(self, channels=512, proj_ch=64, emb_dim=64, max_shift=8.0):
        super().__init__()
        self.max_shift = float(max_shift)
        self.norm = nn.GroupNorm(32, channels, eps=1e-6)
        self.feat_proj = nn.Conv3d(channels, proj_ch, 1)
        pair = proj_ch * 3
        self.emb_proj = nn.Linear(emb_dim, pair * 2)
        self.conv1 = nn.Conv3d(pair, 96, (1, 3, 3), padding=(0, 1, 1))
        self.conv2 = nn.Conv3d(96, 64, (1, 3, 3), padding=(0, 1, 1))
        self.flow_head = nn.Conv3d(64, 5, (1, 3, 3), padding=(0, 1, 1))

    def forward(self, features, source_times, target_times, out_emb):
        device, dtype = features.device, features.dtype
        b, c, _, h, w = features.shape
        src, dst, lo, hi = bracket(source_times, target_times)
        fraction = ((dst - src[lo]) / (src[hi] - src[lo])).to(device=device, dtype=torch.float32)
        lo, hi = lo.to(device), hi.to(device)
        t_out = int(dst.numel())
        p_in = self.feat_proj(F.silu(gn32(features, self.norm)))
        scale, shift = film(self.emb_proj, out_emb, p_in.dtype)
        ys = torch.linspace(-1.0 + 1.0 / h, 1.0 - 1.0 / h, h, device=device)
        xs = torch.linspace(-1.0 + 1.0 / w, 1.0 - 1.0 / w, w, device=device)
        gy, gx = torch.meshgrid(ys, xs, indexing="ij")
        base = torch.stack((gx, gy), dim=-1).view(1, h, w, 2)
        sx, sy = 2.0 / float(w), 2.0 / float(h)
        out = torch.empty((b, c, t_out, h, w), dtype=dtype, device=device)
        step = 8  # temporal slab (memory only; per-token math is independent)
        for t0 in range(0, t_out, step):
            t1 = min(t_out, t0 + step)
            dt = t1 - t0
            lo_s, hi_s = lo[t0:t1], hi[t0:t1]
            p_lo, p_hi = p_in.index_select(2, lo_s), p_in.index_select(2, hi_s)
            pair = torch.cat((p_lo, p_hi, p_hi - p_lo), dim=1)
            sc = scale if scale.shape[2] == 1 else scale[:, :, t0:t1]
            sh = shift if shift.shape[2] == 1 else shift[:, :, t0:t1]
            pair = F.silu(pair * (1.0 + sc) + sh)
            flow = self.flow_head(F.silu(self.conv2(F.silu(self.conv1(pair))))).float()
            fhw = flow.permute(0, 2, 3, 4, 1).reshape(b * dt, h, w, 5)
            m = self.max_shift
            g_lo = torch.stack((base[..., 0] + m * torch.tanh(fhw[..., 0]) * sx,
                                base[..., 1] + m * torch.tanh(fhw[..., 1]) * sy), dim=-1)
            g_hi = torch.stack((base[..., 0] + m * torch.tanh(fhw[..., 2]) * sx,
                                base[..., 1] + m * torch.tanh(fhw[..., 3]) * sy), dim=-1)
            dg = 0.5 * torch.tanh(fhw[..., 4]).view(b, 1, dt, h, w)
            f_lo = features.index_select(2, lo_s).permute(0, 2, 1, 3, 4).reshape(b * dt, c, h, w).float()
            f_hi = features.index_select(2, hi_s).permute(0, 2, 1, 3, 4).reshape(b * dt, c, h, w).float()
            w_lo = F.grid_sample(f_lo, g_lo, mode="bilinear", padding_mode="border", align_corners=False)
            w_hi = F.grid_sample(f_hi, g_hi, mode="bilinear", padding_mode="border", align_corners=False)
            w_lo = w_lo.view(b, dt, c, h, w).permute(0, 2, 1, 3, 4)
            w_hi = w_hi.view(b, dt, c, h, w).permute(0, 2, 1, 3, 4)
            alpha = (fraction[t0:t1].view(1, 1, dt, 1, 1) + dg).clamp(0.0, 1.0)
            out[:, :, t0:t1] = torch.lerp(w_lo, w_hi, alpha).to(dtype)
        return out


class Windowed3DAttentionExt(nn.Module):
    def __init__(self, channels=512, dim=192, heads=6, emb_dim=64, window=(5, 8, 8)):
        super().__init__()
        self.dim, self.heads, self.head_dim, self.window = dim, heads, dim // heads, window
        self.norm = nn.GroupNorm(32, channels, eps=1e-6)
        self.in_proj = nn.Conv3d(channels, dim, 1)
        self.qkv = nn.Linear(dim, dim * 3)
        self.proj = nn.Linear(dim, dim)
        self.emb_proj = nn.Linear(emb_dim, dim * 2)
        self.out_proj = nn.Conv3d(dim, channels, 1)
        wt, wh, ww = window
        self.pos_emb = nn.Parameter(torch.zeros(1, wt * wh * ww, dim))

    def forward(self, x, out_emb):
        b, _, t, h, w = x.shape
        wt, wh, ww = self.window
        pt, ph, pw = (wt - t % wt) % wt, (wh - h % wh) % wh, (ww - w % ww) % ww
        f = self.in_proj(F.silu(gn32(x, self.norm)))
        if pt or ph or pw:
            f = F.pad(f, (0, pw, 0, ph, 0, pt))
        tp, hp, wp = t + pt, h + ph, w + pw
        nt, nh, nw = tp // wt, hp // wh, wp // ww
        n_win, win_len = nt * nh * nw, wt * wh * ww
        fw = f.view(b, self.dim, nt, wt, nh, wh, nw, ww).permute(0, 2, 4, 6, 3, 5, 7, 1)
        fw = fw.contiguous().view(b * n_win, win_len, self.dim) + self.pos_emb.to(f.dtype)
        qkv = self.qkv(fw).view(b * n_win, win_len, 3, self.heads, self.head_dim).permute(2, 0, 3, 1, 4)
        mask = None
        if pt or ph or pw:
            valid = torch.zeros((1, tp, hp, wp), device=x.device, dtype=torch.bool)
            valid[:, :t, :h, :w] = True
            vw = valid.view(1, nt, wt, nh, wh, nw, ww).permute(0, 1, 3, 5, 2, 4, 6).contiguous().view(n_win, win_len)
            if b > 1:
                vw = vw.repeat(b, 1)
            mask = vw[:, None, None, :]
        o = F.scaled_dot_product_attention(qkv[0], qkv[1], qkv[2], attn_mask=mask)
        o = self.proj(o.transpose(1, 2).contiguous().view(b * n_win, win_len, self.dim))
        o = o.view(b, nt, nh, nw, wt, wh, ww, self.dim).permute(0, 7, 1, 4, 2, 5, 3, 6).contiguous()
        o = o.view(b, self.dim, tp, hp, wp)[:, :, :t, :h, :w]
        scale, shift = film(self.emb_proj, out_emb, o.dtype)
        return x + self.out_proj(F.silu(o * (1.0 + scale) + shift))


class MultiScalePyramidExt(nn.Module):
    def __init__(self, channels=512, mid_ch=128, emb_dim=64):
        super().__init__()
        self.norm = nn.GroupNorm(32, channels, eps=1e-6)
        self.in_proj = nn.Conv3d(channels, mid_ch, 1)
        self.dw_s2 = nn.Conv3d(mid_ch, mid_ch, 3, padding=(1, 2, 2), dilation=(1, 2, 2), groups=mid_ch)
        self.dw_t2s2 = nn.Conv3d(mid_ch, mid_ch, 3, padding=(2, 2, 2), dilation=(2, 2, 2), groups=mid_ch)
        self.dw_s4 = nn.Conv3d(mid_ch, mid_ch, 3, padding=(1, 4, 4), dilation=(1, 4, 4), groups=mid_ch)
        self.fuse = nn.Conv3d(mid_ch * 3, mid_ch, 1)
        self.emb_proj = nn.Linear(emb_dim, mid_ch * 2)
        self.out_proj = nn.Conv3d(mid_ch, channels, 1)

    def forward(self, x, out_emb):
        h = self.in_proj(F.silu(gn32(x, self.norm)))
        f = self.fuse(torch.cat((self.dw_s2(h), self.dw_t2s2(h), self.dw_s4(h)), dim=1))
        scale, shift = film(self.emb_proj, out_emb, f.dtype)
        return x + self.out_proj(F.silu(f * (1.0 + scale) + shift))


class DeGhostTemporalBridge(nn.Module):
    def __init__(self, channels=512, mid_ch=128, emb_dim=64, fp32_norm=False, wide_mode="none"):
        super().__init__()
        self.fp32_norm = bool(fp32_norm)
        self.norm = nn.GroupNorm(32, channels, eps=1e-6)
        self.in_proj = nn.Conv3d(channels, mid_ch, 1)
        self.dw_d1 = nn.Conv3d(mid_ch, mid_ch, (5, 3, 3), padding=(2, 1, 1), groups=mid_ch)
        self.dw_d2 = nn.Conv3d(mid_ch, mid_ch, (5, 3, 3), padding=(4, 1, 1), dilation=(2, 1, 1), groups=mid_ch)
        self.fuse = nn.Conv3d(mid_ch * 2, mid_ch, 1)
        self.emb_proj = nn.Linear(emb_dim, mid_ch * 2)
        self.out_proj = nn.Conv3d(mid_ch, channels, 1)
        if wide_mode == "win_attn":
            self.wide_ext = Windowed3DAttentionExt(channels, 192, 6, emb_dim)
        elif wide_mode == "ms_pyramid":
            self.wide_ext = MultiScalePyramidExt(channels, 128, emb_dim)
        else:
            self.wide_ext = None

    def forward(self, x, out_emb):
        nx = gn32(x, self.norm) if self.fp32_norm else self.norm(x)
        h = self.in_proj(F.silu(nx))
        f = self.fuse(torch.cat((self.dw_d1(h), self.dw_d2(h)), dim=1))
        scale, shift = film(self.emb_proj, out_emb, f.dtype)
        x = x + self.out_proj(F.silu(f * (1.0 + scale) + shift))
        return self.wide_ext(x, out_emb) if self.wide_ext is not None else x


class C16MotionRefiner(nn.Module):
    def __init__(self, channels=512, mid_ch=128, emb_dim=64):
        super().__init__()
        self.in_proj = nn.Conv3d(channels, mid_ch, 1)
        self.mot_proj = nn.Conv3d(1, mid_ch, 1)
        self.emb_proj = nn.Linear(emb_dim, mid_ch * 2)
        self.dw = nn.Conv3d(mid_ch, mid_ch, 3, padding=1, groups=mid_ch)
        self.pw = nn.Conv3d(mid_ch, mid_ch, 1)
        self.out_proj = nn.Conv3d(mid_ch, 8, 1)

    def forward(self, h, out_emb):
        if h.shape[2] > 1:
            td = h.float().diff(dim=2).abs().mean(dim=1, keepdim=True)
            mot = 0.5 * (torch.cat((td[:, :, :1], td), dim=2) + torch.cat((td, td[:, :, -1:]), dim=2))
            mot = mot.clamp(0.0, 4.0).to(h.dtype)
        else:
            mot = h.new_zeros((h.shape[0], 1, *h.shape[2:]))
        f = self.in_proj(h) + self.mot_proj(mot)
        scale, shift = film(self.emb_proj, out_emb, f.dtype)
        f = F.silu(f * (1.0 + scale) + shift)
        return self.out_proj(F.silu(self.pw(self.dw(f))))


class RFLoRAConv3d(nn.Module):
    def __init__(self, channels=512, rank=32):
        super().__init__()
        self.down = nn.Conv3d(channels, rank, 3, padding=1, bias=False)
        self.up = nn.Conv3d(rank, channels, 1, bias=False)

    def forward(self, x):
        return self.up(self.down(x))


def mlp(i, hdim, o):
    return nn.Sequential(nn.Linear(i, hdim), nn.SiLU(), nn.Linear(hdim, o))


class TemporalLatentUpscaler(nn.Module):
    """`MiniMaxH3TemporalLatentUpscaler` (base 3D upscaler + temporal/phase/deghost/V3 heads)."""

    def __init__(self, block_kinds_in, block_kinds_out, in_channels=24, channels=512, temporal_kernel=5,
                 has_temporal=True, has_phase=False, has_deghost=False, deghost_fp32_norm=False,
                 deghost_wide_mode="none", has_motion_warp=False, has_c16_head=False, has_rf_head=False,
                 rf_lora_rank=32, rf_steps=2, rf_sigma_init=0.20, native_4x=False, max_t_embed=2.0):
        super().__init__()
        self.conv_in = nn.Conv3d(in_channels, channels, 3, padding=1)
        self.embed = mlp(1, 64, 64)
        mk = lambda kind: TemporalDWBlock(channels, temporal_kernel) if kind == "dw" else ResBlockEmb3D(channels)
        self.in_blocks = nn.ModuleList(mk(k) for k in block_kinds_in)
        self.out_blocks = nn.ModuleList(mk(k) for k in block_kinds_out)
        self.norm_out = nn.GroupNorm(32, channels)
        self.conv_out = nn.Conv3d(channels, in_channels, 3, padding=1)
        self.has_temporal, self.has_phase = has_temporal, has_phase
        self.has_rf_head, self.rf_steps, self.rf_sigma_init = bool(has_rf_head), int(rf_steps), float(rf_sigma_init)
        self.native_4x, self.max_t_embed = bool(native_4x), float(max_t_embed)
        self.t_embed = mlp(1, 64, 64) if has_temporal else None
        self.in_phase_mlp = mlp(8, 64, 64) if has_phase else None
        self.out_phase_mlp = mlp(21, 128, 64) if has_phase else None
        self.deghost_bridge = (DeGhostTemporalBridge(channels, 128, 64, deghost_fp32_norm, deghost_wide_mode)
                               if has_deghost else None)
        self.motion_warp = MotionWarpTemporalResampler(channels, 64, 64, 8.0) if has_motion_warp else None
        self.c16_head = C16MotionRefiner(channels, 128, 64) if has_c16_head else None
        if has_rf_head:
            self.rf_conv_in = nn.Conv3d(48, channels, 3, padding=1)
            self.rf_sigma_embed = mlp(1, 64, 64)
            self.rf_in_loras = nn.ModuleDict()
            for i, k in enumerate(block_kinds_in):
                if k == "res":
                    self.rf_in_loras[f"b{i}_in"] = RFLoRAConv3d(channels, rf_lora_rank)
                    self.rf_in_loras[f"b{i}_out"] = RFLoRAConv3d(channels, rf_lora_rank)
            self.rf_out_loras = nn.ModuleDict()
            for i, k in enumerate(block_kinds_out):
                if k == "res":
                    self.rf_out_loras[f"b{i}_in"] = RFLoRAConv3d(channels, rf_lora_rank)
                    self.rf_out_loras[f"b{i}_out"] = RFLoRAConv3d(channels, rf_lora_rank)
            self.rf_norm_out = nn.GroupNorm(32, channels, eps=1e-5)
            self.rf_conv_out = nn.Conv3d(channels, in_channels, 3, padding=1)

    @staticmethod
    def run_blocks(blocks, x, emb, loras=None):
        for i, blk in enumerate(blocks):
            if loras is not None and isinstance(blk, ResBlockEmb3D):
                x = blk(x, emb, loras[f"b{i}_in"], loras[f"b{i}_out"])
            else:
                x = blk(x, emb)
        return x

    def head(self, x, out_emb, use_c16):
        h = F.silu(gn32(x, self.norm_out))
        out = self.conv_out(h)
        if use_c16 and self.c16_head is not None:
            out = torch.cat((out[:, :16], out[:, 16:] + self.c16_head(h, out_emb)), dim=1)
        return out

    def _predict_rf_x0(self, z_t, z_init, t_scalar, mean, std):
        zero = torch.zeros((1, 1), device=z_t.device, dtype=z_t.dtype)
        emb = self.embed(zero)
        if self.t_embed is not None:
            emb = emb + self.t_embed(zero)
        emb = emb + self.rf_sigma_embed(torch.full((1, 1), float(t_scalar), device=z_t.device, dtype=z_t.dtype))
        h = self.rf_conv_in(torch.cat(((z_t - mean) / std, (z_init - mean) / std), dim=1))
        h = self.run_blocks(self.in_blocks, h, emb, self.rf_in_loras)
        h = self.run_blocks(self.out_blocks, h, emb, self.rf_out_loras)
        return z_init + self.rf_conv_out(F.silu(gn32(h, self.rf_norm_out))) * std

    def _sample_rf(self, z_init, mean, std, steps=None, sigma_init=None, seed=42):
        n = self.rf_steps if steps is None else int(steps)
        if n <= 0 or not self.has_rf_head:
            return z_init
        sig0 = self.rf_sigma_init if sigma_init is None else float(sigma_init)
        gen = torch.Generator(device=z_init.device)
        gen.manual_seed(int(seed))
        eps = torch.randn(z_init.shape, generator=gen, device=z_init.device, dtype=torch.float32)
        z = (z_init.float() + sig0 * std.float() * eps).to(z_init.dtype)
        ts = torch.linspace(1.0, 0.0, n + 1).tolist()
        for i in range(n):
            x0 = self._predict_rf_x0(z, z_init, ts[i], mean, std)
            if ts[i + 1] <= 0.0:
                z = x0
            else:
                r = ts[i + 1] / ts[i]
                z = (r * z.float() + (1.0 - r) * x0.float()).to(z_init.dtype)
        return z

    @torch.no_grad()
    def forward_temporal(self, x, target_hw=None, spatial_scale=1.0, ratio=1.0, needs_temporal=False,
                         source_times=None, target_times=None, uniform_first=False, uniform_times=None,
                         target_source_times=None, t_embed_max=None, rf_steps=None, rf_seed=42):
        eff_scale = ((target_hw[0] / x.shape[3] + target_hw[1] / x.shape[4]) / 2.0) if target_hw is not None \
            else float(spatial_scale)
        mean = torch.tensor(LATENTS_MEAN, device=x.device, dtype=x.dtype).view(1, -1, 1, 1, 1)
        std = torch.tensor(LATENTS_STD, device=x.device, dtype=x.dtype).view(1, -1, 1, 1, 1)
        x = (x - mean) / std  # trained on H3 latents normalized a second time with the VAE stats
        emb = self.embed(torch.full((1, 1), eff_scale - 1.0, device=x.device, dtype=x.dtype))
        if self.t_embed is not None:
            cap = self.max_t_embed if t_embed_max is None else float(t_embed_max)
            emb = emb + self.t_embed(torch.full((1, 1), min(float(ratio) - 1.0, cap), device=x.device, dtype=x.dtype))
        if self.in_phase_mlp is not None and needs_temporal and source_times is not None and target_times is not None:
            in_emb = emb + self.in_phase_mlp(in_phase_features(x.shape[2], x.device, x.dtype))
            out_emb = emb + self.out_phase_mlp(out_phase_features(source_times, target_times, x.device, x.dtype))
        else:
            in_emb = out_emb = emb
        x = self.run_blocks(self.in_blocks, self.conv_in(x), in_emb)
        if needs_temporal:
            x = self.motion_warp(x, source_times, target_times, out_emb) if self.motion_warp is not None \
                else resample_temporal(x, source_times, target_times)
            if self.deghost_bridge is not None:
                x = self.deghost_bridge(x, out_emb)
        if target_hw is not None and tuple(x.shape[3:]) != tuple(target_hw):
            x = F.interpolate(x, size=(x.shape[2], *target_hw), mode="trilinear", align_corners=False)
        x = self.run_blocks(self.out_blocks, x, out_emb)
        out = self.head(x, out_emb, needs_temporal)
        del x
        if uniform_first:
            out = resample_temporal(out, uniform_times, target_source_times)
        z = torch.addcmul(mean, out, std)
        if needs_temporal and self.has_rf_head:
            z = self._sample_rf(z, mean, std, steps=rf_steps, seed=rf_seed)
        return z


def _strip_prefix(sd: dict) -> dict:
    for prefix in ("model.", "upscaler.", "module."):
        if any(k.startswith(prefix) for k in sd):
            sd = {k[len(prefix):] if k.startswith(prefix) else k: v for k, v in sd.items()}
    return sd


def _kinds(sd: dict, prefix: str) -> list[str]:
    idx = sorted({int(k.split(".")[1]) for k in sd if k.startswith(prefix + ".")})
    return ["dw" if f"{prefix}.{i}.dwconv.weight" in sd else "res" for i in idx]


def load_upscaler(path, device="cpu", dtype=None) -> tuple[TemporalLatentUpscaler, dict]:
    """Strict load (zero missing/unexpected keys). Returns (model, info)."""
    path = str(path)
    sd = _strip_prefix(load_file(path, device="cpu"))
    with safe_open(path, framework="pt", device="cpu") as f:
        meta = f.metadata() or {}
    if "spatial_residual.depthwise.weight" in sd:
        raise ValueError("TaoMate spatial-only checkpoint is not a temporal upscaler")
    truthy = lambda v: str(v).strip().lower() in ("1", "true", "yes")
    native_4x = truthy(meta.get("native_4x", ""))
    if "deghost_bridge.wide_ext.qkv.weight" in sd:
        wide = "win_attn"
    elif "deghost_bridge.wide_ext.dw_s4.weight" in sd:
        wide = "ms_pyramid"
    else:
        wide = str(meta.get("deghost_wide_mode", "none"))
    cfg = dict(
        in_channels=sd["conv_in.weight"].shape[1], channels=sd["conv_in.weight"].shape[0],
        temporal_kernel=sd["in_blocks.1.dwconv.weight"].shape[2],
        has_temporal="t_embed.0.weight" in sd,
        has_phase="in_phase_mlp.0.weight" in sd and "out_phase_mlp.0.weight" in sd,
        has_deghost="deghost_bridge.out_proj.weight" in sd,
        deghost_fp32_norm=truthy(meta.get("deghost_fp32_norm", "0")), deghost_wide_mode=wide,
        has_motion_warp="motion_warp.flow_head.weight" in sd, has_c16_head="c16_head.out_proj.weight" in sd,
        has_rf_head="rf_conv_in.weight" in sd and "rf_conv_out.weight" in sd,
        rf_lora_rank=int(sd["rf_in_loras.b0_in.down.weight"].shape[0]) if "rf_in_loras.b0_in.down.weight" in sd
        else int(meta.get("rf_lora_rank", "32")),
        rf_steps=int(meta.get("rf_steps", "2")), rf_sigma_init=float(meta.get("rf_sigma_init", "0.20")),
        native_4x=native_4x, max_t_embed=float(meta.get("max_t_embed", "3.0" if native_4x else "2.0")),
    )
    model = TemporalLatentUpscaler(_kinds(sd, "in_blocks"), _kinds(sd, "out_blocks"), **cfg)
    wdtype = dtype or sd["conv_in.weight"].dtype
    missing, unexpected = model.load_state_dict(sd, strict=False)
    if missing or unexpected:
        raise RuntimeError(f"state_dict mismatch: missing={missing} unexpected={unexpected}")
    model.to(device=device, dtype=wdtype).requires_grad_(False).eval()
    info = {**cfg, "meta": meta, "dtype": str(wdtype), "tensors": len(sd), "missing": list(missing),
            "unexpected": list(unexpected)}
    return model, info
