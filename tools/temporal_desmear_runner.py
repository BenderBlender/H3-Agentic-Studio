"""Unified standalone runner and registry for Skill #12 temporal de-smear systems.

Pure Python stdlib at import time so both C:\\Python310\\python.exe (Studio / Tela Flow)
and work/regenerate/python/python.exe (PyTorch 3.12) can import this module cleanly.

Escalation & Default Policy (see knowledge_base/12_temporal_desmear/SKILL.md & AGENT_DECISION_PLAYBOOK.md):
  - DEFAULT (Temporal Upscale): `(Draft) + (LMS Chrono)` (`lms_chrono`) — single-pass LMS Enhance 1x with
    Chrono Trigger 1x–4x dilation + H3-Re-Time-v1 0.40 inside the LMS pass (`h3_lms_restore.py --chrono-trigger`,
    `bin_retime/tela_retime.exe` + `H3-VAE-MT FP16`), 100% commercial-clean, 28.9 min / 15 s (replaces the old
    40.4 min `Chrono v3 + standard LMS 1x` chain that re-packed frames into un-dilated 1-4-4-4 tokens and lost
    sharpness + ramp recoil). Regular calm drafts keep fast un-dilated `LMS 1x` (`12.8 min`).
  - HQ BACKUP ("higher quality"): `Chrono Draft + (LMS Chrono)` (`chrono_lms_chrono_hq`) — 2-pass
    `Chrono Trigger v3` -> `LMS Chrono`, 56.5 min / 15 s (#1 on all sharpness and ramp vibration metrics).
  - Raw Chrono Trigger v3 (`chrono_trigger`, 27.6 min / 15 s, QA 9.3/10, dE 6.26) stays selectable.
  - Alternatives:
      * MAINodes De-RoPE (`derope_pika`, 6.3–8.1 min / 5 s, commercial-ok): fast alternative for continuous lateral
        runs/waving props & sparks (warn about dE 9.4–11.7 color shift, signage swaps, and 2D flicker).
      * HyRo34 V3 (`hyro_v3_ultra`, 7.1–8.9 min / 5 s, CC BY-NC 4.0 non-commercial): short bursts & strict color/signage.
      * Alex240z ReTime 1-1-1-1 + 3D VAE Roundtrip (`retime_pika_roundtrip`, 10.5–29 min / 5 s): cleanest flat 2D ink contours.
  - Always run at 1x draft resolution BEFORE Stage 2 spatial 2K upscaling (Tessera HQ6 / RelayVSR x2).

Zero ComfyUI.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import time
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
TOOLS_DIR = ROOT / "tools"
PORTS_DIR = TOOLS_DIR / "temporal_desmear"
BIN_DIR = ROOT / "bin"
BIN_RETIME_DIR = ROOT / "bin_retime"
REGEN_PYTHON = ROOT / "work" / "regenerate" / "python" / "python.exe"
STUDIO_PYTHON = Path(r"C:\Python310\python.exe")

BASE_MODELS = Path(r"M:\Models")
V_MODELS = Path(os.environ.get("TELA_MODELS") or r"V:\Tela_Models")
TEMP_DIR = Path(r"V:\Tela_Cache\tmp")
KB_DEMOS_DIR = Path(os.environ.get("TELA_OUTPUT_DIR") or r"V:\Tela_Output") / "Knowledge_Base_Demos" / "12_temporal_desmear"

# Exact model paths (kept in sync with tools/temporal_desmear/{common,hyro_port,derope_port,retime_port}.py)
BIN_TELA = BIN_DIR / "tela.exe"
BIN_RETIME = BIN_RETIME_DIR / "tela_retime.exe"
FFMPEG = BIN_DIR / "ffmpeg.exe"
FFPROBE = BIN_DIR / "ffprobe.exe"

FL2VA_CKPT = BASE_MODELS / r"diffusion_models\H3\minimax_h3_fl2va_pruned_int8_convrot.safetensors"
REF2VA_CKPT = BASE_MODELS / r"diffusion_models\H3\minimax_h3_ref2va_pruned_int8_convrot.safetensors"
TEXT_ENCODER = BASE_MODELS / r"text_encoders\H3\qwen3vl_32b_minimax_h3_int8_convrot.safetensors"
VIDEO_VAE = BASE_MODELS / r"vae\H3\minimax_h3_video_vae_fp16.safetensors"
VIDEO_VAE_DECODE = BASE_MODELS / r"vae\H3\int8\minimax_h3_video_vae_int8_convrot.safetensors"
AUDIO_VAE = BASE_MODELS / r"vae\H3\minimax_h3_audio_vae_fp32.safetensors"
TURBO8_LORA = BASE_MODELS / r"loras\H3\Minimax-h3-Turbo\minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors"
TURBO4_LORA = BASE_MODELS / r"loras\H3\Minimax-h3-Turbo\minimax_h3_fl2v_turbo_4step_v1.0_768p_comfyui_bf16.safetensors"

HYRO_V3_WEIGHTS = V_MODELS / r"temporal_desmear\weights\minimax_h3_temporal_upscaler_4x_desmear_v3_bf16.safetensors"
DOPEREF_CKPT = V_MODELS / r"temporal_desmear\weights\minimax_h3_hybrid_fl2va_ref2va_DopeRef_pruned_int8_convrot.safetensors"
FLASHGEN_LORA = V_MODELS / r"temporal_desmear\weights\minimax_h3_4step_lora_flashgen_v1.0_768p_fl2va_pruned_avg_rank_13_bf16.safetensors"

PIKA_FL2VA_LORA = V_MODELS / r"loras\pika_h3_flex_fl2va_v1_bf16.safetensors"
RETIME_LORA = V_MODELS / r"temporal_desmear\weights\H3-Re-Time-v1.safetensors"
LMS_LORA = BASE_MODELS / r"loras\H3\Minimax-H3-ComfyUI\loras\minimax_h3_lms_v1.0_r64.safetensors"
TAOMATE_LORA = BASE_MODELS / r"loras\H3\TaoMate-H3\KJ\minimax_h3_taomate_3step_lora_avg_rank_19_bf16.safetensors"
VIDEO_VAE_MT = V_MODELS / r"vae\minimax_h3_video_vae_mt_fp16.safetensors"
T1_IMAGE_VAE = BASE_MODELS / r"vae\H3\01_One_Frame_Vae\minimax_h3_t1_image_vae_step1597.safetensors"
IMAGE_VAE_DEC = V_MODELS / r"vae\ostris_h3_image_vae_fp16.safetensors"

DEFAULT_SYSTEM = "lms_chrono"

ESCALATION_POLICY_RU = (
    "По умолчанию для темпорального апскейла (Skill #12 · v2.1) используется "
    "(Черновик) + (LMS Chrono) (lms_chrono, 1 проход h3_lms_restore.py --chrono-trigger, 100% коммерчески чистый, "
    "28.9 мин / 15 с вместо 40.4 мин): растяжение Chrono 3×–4× (362→1042f) работает ВНУТРИ прохода LMS "
    "(TaoMate 1.0 + LMS 0.85 + ReTime 0.40 + H3-VAE-MT FP16), сохраняя резкость (ten_all +14.23%), ghost 0.3347 (#1) "
    "и отдачу рампы (ramp_res 4.799 #1). Обычные спокойные черновики остаются на быстром LMS 1× (12.8 мин). "
    "Запасной HQ-вариант: Хроно Черновик + (LMS Chrono) (chrono_lms_chrono_hq, 2 прохода, 56.5 мин / 15 с — #1 по всем "
    "метрикам резкости и рампы: lap_all +16.61%, ten_all +23.56%, ramp_osc 111.9%). "
    "Сырой Chrono Trigger v3 (chrono_trigger, 27.6 мин, QA 9.3/10) оставлен как отдельный режим. "
    "Альтернативы: De-RoPE (быстрый коммерч., ΔE 9.4–12.6), HyRo34 V3 (CC BY-NC 4.0, некоммерч.), "
    "Alex240z ReTime + 3D VAE (эталон плоской 2D-туши, 10.5–29 мин / 5 с)."
)

DESMEAR_SYSTEMS: list[dict[str, Any]] = [
    {
        "id": "lms_chrono",
        "tier": 1,
        "method": "lms_chrono",
        "preset": "ours_taomate_ref",
        "title": "По умолчанию · (Черновик) + (LMS Chrono) (1 проход, быстро, коммерч.)",
        "short_title": "LMS Chrono",
        "commercial_ok": True,
        "license": "MIT / TaoMate-H3 / H3-Re-Time-v1 / MiniMax H3 (100% коммерчески чистый, без CC BY-NC 4.0)",
        "est_time_5s": "~8–10 мин (15 с: ~28.9 мин, вместо 40.4 мин)",
        "best_for": (
            "Основной выбор по умолчанию для темпорального апскейла (v2.1): запускает адаптивное растяжение Chrono "
            "(1×–4×, 362→1042f) ВНУТРИ прохода LMS Enhance 1× (TaoMate 1.0 + LMS 0.85 + ReTime 0.40 + H3-VAE-MT FP16). "
            "На 15 с автомобиле: ten_all +14.23%, ten_mot +11.74%, ghost 0.3347 (#1), hood_dL +0.34, "
            "отдача рампы ramp_res_mag_rms 4.799 (#1) и ramp_jerk 123.9%. Быстрее прежней связки на 11.5 мин."
        ),
        "warnings": [
            "В 1 проход поверх обычного сырого черновика Stage 1 (без предварительного Chrono и без второго обычного LMS 1×). "
            "Обычные спокойные сцены без быстрого экшена оставляйте на стандартном быстром LMS 1× (12.8 мин / 15 с).",
            "Для максимальной резкости (номер, логотипы, мелкие щепки рампы) переключитесь на запасной HQ-вариант "
            "chrono_lms_chrono_hq (56.5 мин / 15 с).",
        ],
        "flow_node": "desmear.chrono_trigger",
        "flow_template": "temporal_upscale_chrono_standard",
        "required_keys": [
            "bin_retime", "bin_tela", "studio_python", "regen_python",
            "ref2va_ckpt", "taomate_lora", "lms_lora", "retime_lora",
            "text_enc", "video_vae", "video_vae_dec", "video_vae_mt", "audio_vae",
        ],
    },
    {
        "id": "chrono_lms_chrono_hq",
        "tier": 1,
        "method": "chrono_hq",
        "preset": "dilate_auto",
        "title": "Запасной HQ · Хроно Черновик + (LMS Chrono) (2 прохода, макс. качество, коммерч.)",
        "short_title": "Chrono + LMS Chrono HQ",
        "commercial_ok": True,
        "license": "MIT / Pika-H3-Flex / TaoMate-H3 / H3-Re-Time-v1 / MiniMax H3 (100% коммерчески чистый)",
        "est_time_5s": "~15–18 мин (15 с: ~56.5 мин)",
        "best_for": (
            "Запасной вариант для более высокого качества (v2.1): сначала очищает черновик через Chrono Trigger v3 "
            "(27.6 мин / 15 с), затем прогоняет LMS Chrono (28.8 мин / 15 с). Абсолютный #1 на 15 с автомобиле: "
            "lap_all +16.61%, ten_all +23.56%, lap_mot +17.68%, ten_mot +23.57%, читаемый номер R A / 123–125, "
            "KÄRCHER и отдача рампы ramp_osc 111.9%, ramp_jerk 118.2%."
        ),
        "warnings": [
            "Медленнее дефолтного lms_chrono примерно в 2× (56.5 мин vs 28.9 мин на 15 с). Используйте для финальных "
            "экшен-шотов, где критичны мелкие надписи, искры и текстуры перед 2K Tessera HQ6.",
        ],
        "flow_node": "desmear.chrono_trigger",
        "flow_template": "temporal_upscale_chrono_hq",
        "required_keys": [
            "bin_retime", "bin_tela", "studio_python", "regen_python",
            "fl2va_ckpt", "pika_lora", "ref2va_ckpt", "taomate_lora", "lms_lora", "retime_lora",
            "text_enc", "video_vae", "video_vae_dec", "video_vae_mt", "audio_vae",
        ],
    },
    {
        "id": "chrono_trigger",
        "tier": 1,
        "method": "chrono",
        "preset": "dilate_auto",
        "title": "Chrono Trigger v3 · Сырой де-смир без LMS (авто-маска + Lab Lock, коммерч.)",
        "short_title": "Chrono Trigger",
        "commercial_ok": True,
        "license": "MIT / Pika-H3-Flex / H3-Re-Time-v1 / MiniMax H3 (100% коммерчески чистый, без CC BY-NC 4.0)",
        "est_time_5s": "~6.5–8.2 мин (15 с: ~27.6 мин)",
        "best_for": (
            "Отдельный режим сырого Chrono Trigger v3 без LMS (QA 9.3/10, dE 6.26): сам строит 8-DOF Homography "
            "и гистерезисную маску объекта (1×–3×), использует Pika FL2VA 1.0 + H3-Re-Time-v1 0.40 с in-DiT spatial mask "
            "(inject=0.36), 4-полосный Local Lab Lock и H3-VAE-MT FP16. На 15 с автомобиле: lap_mot +8.74%, ten_mot +15.68%."
        ),
        "warnings": [
            "Не запускайте обычный нерастянутый LMS 1× поверх Chrono Trigger v3 — это снижает резкость (lap_all -9.89%) "
            "и гасит тряску рампы. Вместо этого используйте lms_chrono (по умолчанию) или chrono_lms_chrono_hq (HQ).",
        ],
        "flow_node": "desmear.chrono_trigger",
        "flow_template": "temporal_upscale_chrono_1x",
        "required_keys": [
            "bin_retime", "bin_tela", "studio_python", "regen_python",
            "fl2va_ckpt", "pika_lora", "retime_lora", "text_enc",
            "video_vae", "video_vae_dec", "audio_vae",
        ],
    },
    {
        "id": "hyro_v3_ultra",
        "tier": 1,
        "method": "hyro",
        "preset": "author_ultra_v2",
        "title": "Ступень 1 · HyRo34 V3 (всплески, цвет/вывески, CC BY-NC 4.0)",
        "short_title": "HyRo34 V3",
        "commercial_ok": False,
        "license": "CC BY-NC 4.0 (некоммерческая база George0667)",
        "est_time_5s": "~7.1–8.9 мин (чистый DiT ~1.0–1.7 мин)",
        "best_for": (
            "Со-фаворит Ступени 1 для коротких всплесков движения и строгого сохранения цвета, поз и вывесок "
            "(psnr_static 50.6 дБ, ΔE 3.47 на R_raw, +15.5% lap_motion на R/D)."
        ),
        "warnings": [
            "Базовые веса HyRo34 V3 имеют лицензию CC BY-NC 4.0 (только некоммерческое использование). "
            "Для коммерческих проектов выберите De-RoPE (Ступень 1) или ReTime (Ступень 2).",
            "На непрерывном поперечном беге и постоянных взмахах (L_raw) дефолтный max_avg_dilation=2.40 "
            "упирается в потолок (шлейф почти как у Baseline) — для таких шотов лучше De-RoPE или увеличение dilation / full_3x.",
        ],
        "flow_node": "desmear.hyro_v3",
        "flow_template": "temporal_desmear_hyro_fast",
        "required_keys": ["bin_retime", "regen_python", "hyro_weights", "doperef_ckpt", "flashgen_lora", "text_enc", "video_vae", "video_vae_dec"],
    },
    {
        "id": "derope_pika",
        "tier": 1,
        "method": "derope",
        "profile": "author_pika",
        "title": "Ступень 1 · MAINodes De-RoPE (поперечный бег/взмахи/искры, коммерч.)",
        "short_title": "De-RoPE",
        "commercial_ok": True,
        "license": "MIT / MiniMax H3 (коммерчески допустимо по лицензии H3)",
        "est_time_5s": "~6.3–8.1 мин",
        "best_for": (
            "Со-фаворит Ступени 1 (№1 скорость/качество): поперечный бег вдоль кадра и непрерывные взмахи "
            "(победитель L_raw: 124→362к, +53.2% lap_motion за 6.3 мин), искры/брызги (+64% ср. на R/D) и все коммерч. задачи."
        ),
        "warnings": [
            "Возможны сдвиг оттенка (ΔE 9.4–11.7), подмена мелких фоновых знаков (R_raw f68/f93), лёгкий сдвиг фазы (L_raw f96) "
            "и повышенное мерцание/сдвиги поз в классической 2D-анимации (D_lms f61); при строгом сохранении сцены используйте HyRo34 V3 (NC) или ReTime (Ступень 2).",
        ],
        "flow_node": "desmear.derope",
        "flow_template": "temporal_desmear_derope_fast",
        "required_keys": ["bin_tela", "bin_retime", "regen_python", "fl2va_ckpt", "pika_lora", "text_enc", "video_vae", "video_vae_dec"],
    },
    {
        "id": "retime_pika_roundtrip",
        "tier": 2,
        "method": "retime",
        "preset": "author_pika",
        "post_mode": "vae_roundtrip",
        "title": "Ступень 2 · Alex240z ReTime + 3D VAE Roundtrip (макс. качество, медленнее)",
        "short_title": "ReTime + 3D VAE",
        "commercial_ok": True,
        "license": "MIT + H3-Re-Time-v1 / MiniMax H3",
        "est_time_5s": "~10.5–13.1 мин (1.7–2.2 Мп рефов) / ~26.5–28.9 мин (6 рефов :max)",
        "best_for": (
            "Максимальное качество и чистота контуров 2D-анимации (№1 на D_raw/D_lms), коммерческих сцен со знаками "
            "и чистый №2 на L_raw без дрейфа цвета/фазы (ΔE 5.17, 1-1-1-1 + сшивка мерцания через 3D Video-VAE)."
        ),
        "warnings": [
            "Небыстро: на 5 с видео занимает ~10.5 мин (1.7 Мп рефов), ~12.5–13.1 мин (2.2 Мп) или ~26.5–28.9 мин (6 рефов в :max). "
            "Для ускорения в ~2× на тяжёлых фото-референсах переключите ref_image_size на h3_1_5mp.",
        ],
        "flow_node": "desmear.retime",
        "flow_template": "temporal_desmear_retime_hq",
        "required_keys": ["bin_retime", "bin_tela", "studio_python", "regen_python", "fl2va_ckpt", "pika_lora", "retime_lora", "t1_image_vae", "image_vae_dec", "text_enc", "video_vae", "video_vae_dec"],
    },
    {
        "id": "retime_pika_flow",
        "tier": 2,
        "method": "retime",
        "preset": "author_pika",
        "post_mode": "flow_bilateral",
        "title": "Ступень 2 · Alex240z ReTime + Flow Bilateral (мягкий фон)",
        "short_title": "ReTime + Flow",
        "commercial_ok": True,
        "license": "MIT + H3-Re-Time-v1 / MiniMax H3",
        "est_time_5s": "~10.5–13.1 мин (1.7–2.2 Мп рефов) / ~26.5–28.9 мин (6 рефов :max)",
        "best_for": "Стабильный гладкий фон без мерцания (DIS optical flow bilateral), ценой лёгкого смягчения движения.",
        "warnings": [
            "Небыстро (~10.5–29 мин на 5 с). Для максимальной резкости контуров предпочтительнее vae_roundtrip.",
        ],
        "flow_node": "desmear.retime",
        "flow_template": "temporal_desmear_retime_hq",
        "required_keys": ["bin_retime", "studio_python", "regen_python", "fl2va_ckpt", "pika_lora", "retime_lora", "t1_image_vae", "image_vae_dec", "text_enc", "video_vae"],
    },
    {
        "id": "retime_pika_raw",
        "tier": 2,
        "method": "retime",
        "preset": "author_pika",
        "post_mode": "raw",
        "title": "Ступень 2 · Alex240z ReTime Raw 1-1-1-1 (сырой покадровый)",
        "short_title": "ReTime Raw",
        "commercial_ok": True,
        "license": "MIT + H3-Re-Time-v1 / MiniMax H3",
        "est_time_5s": "~10.5–13.1 мин (1.7–2.2 Мп рефов) / ~26.5–28.9 мин (6 рефов :max)",
        "best_for": "Максимальная сырая покадровая чёткость 1-1-1-1 (допустим лёгкий покадровый шиммер).",
        "warnings": [
            "Небыстро (~10.5–29 мин на 5 с). Без 3D VAE roundtrip возможно лёгкое мерцание фактур между кадрами.",
        ],
        "flow_node": "desmear.retime",
        "flow_template": "temporal_desmear_retime_hq",
        "required_keys": ["bin_retime", "regen_python", "fl2va_ckpt", "pika_lora", "retime_lora", "t1_image_vae", "image_vae_dec", "text_enc"],
    },
]

_SYSTEM_BY_ID = {item["id"]: item for item in DESMEAR_SYSTEMS}


def list_systems() -> list[dict[str, Any]]:
    return [dict(item) for item in DESMEAR_SYSTEMS]


def get_system(system_id: str) -> dict[str, Any]:
    key = (system_id or DEFAULT_SYSTEM).strip()
    if key not in _SYSTEM_BY_ID:
        raise ValueError(f"Unknown temporal de-smear system {system_id!r}; expected one of {list(_SYSTEM_BY_ID)}")
    return dict(_SYSTEM_BY_ID[key])


def padded_h3_frames(count: int) -> int:
    """Return smallest valid H3 3D Video-VAE frame count >= count (1 or 5 + 17*k)."""
    if count <= 0:
        raise ValueError(f"Frame count must be positive, got {count}")
    if count <= 5:
        return 5
    return 5 + 17 * ((count - 5 + 16) // 17)


def latent_t_for_frames(frames: int) -> int:
    """Return 3D H3 latent time tokens for a valid 5 + 17*k pixel clip."""
    if frames == 1:
        return 1
    if frames < 5 or (frames - 5) % 17 != 0:
        raise ValueError(f"Frame count {frames} is not 5 + 17*k")
    return ((frames - 5) // 17) * 5 + 2


def round32(value: int) -> int:
    return max(32, int(round(value / 32.0)) * 32)


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _runtime_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    TEMP_DIR.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(
        TEMP=str(TEMP_DIR),
        TMP=str(TEMP_DIR),
        TMPDIR=str(TEMP_DIR),
        TELA_MODELS=str(V_MODELS),
        COMFYUI_MODELS="off",
        TELA_VRAM_BUDGET=env.get("TELA_VRAM_BUDGET", "18gb"),
        TELA_GPU_LIMIT=env.get("TELA_GPU_LIMIT", "80"),
        TELA_OVERWRITE="0",
        PYTHONWARNINGS="ignore",
        PYTHONUTF8="1",
    )
    if extra:
        env.update({str(k): str(v) for k, v in extra.items()})
    return env


def _component_paths() -> dict[str, Path]:
    return {
        "bin_tela": BIN_TELA,
        "bin_retime": BIN_RETIME,
        "ffmpeg": FFMPEG,
        "ffprobe": FFPROBE,
        "regen_python": REGEN_PYTHON,
        "studio_python": STUDIO_PYTHON,
        "fl2va_ckpt": FL2VA_CKPT,
        "ref2va_ckpt": REF2VA_CKPT,
        "text_enc": TEXT_ENCODER,
        "video_vae": VIDEO_VAE,
        "video_vae_dec": VIDEO_VAE_DECODE,
        "audio_vae": AUDIO_VAE,
        "turbo8_lora": TURBO8_LORA,
        "turbo4_lora": TURBO4_LORA,
        "hyro_weights": HYRO_V3_WEIGHTS,
        "doperef_ckpt": DOPEREF_CKPT,
        "flashgen_lora": FLASHGEN_LORA,
        "pika_lora": PIKA_FL2VA_LORA,
        "retime_lora": RETIME_LORA,
        "lms_lora": LMS_LORA,
        "taomate_lora": TAOMATE_LORA,
        "video_vae_mt": VIDEO_VAE_MT,
        "t1_image_vae": T1_IMAGE_VAE,
        "image_vae_dec": IMAGE_VAE_DEC,
    }


def check_temporal_desmear_health() -> dict[str, Any]:
    comps = _component_paths()
    present = {k: p.is_file() for k, p in comps.items()}
    systems_out: list[dict[str, Any]] = []
    for sys_item in DESMEAR_SYSTEMS:
        miss = [str(comps[k]) for k in sys_item["required_keys"] if not present.get(k, False)]
        if not present["ffmpeg"] or not present["ffprobe"]:
            for k in ("ffmpeg", "ffprobe"):
                if not present[k]:
                    miss.append(str(comps[k]))
        entry = dict(sys_item)
        entry["ready"] = not miss
        entry["missing"] = miss
        systems_out.append(entry)

    kb_viewer = KB_DEMOS_DIR / "Compare_Temporal_Desmear.html"
    return {
        "ok": all(s["ready"] for s in systems_out if s["tier"] == 1),
        "all_ready": all(s["ready"] for s in systems_out),
        "default_system": DEFAULT_SYSTEM,
        "escalation_policy": ESCALATION_POLICY_RU,
        "kb_demos_dir": str(KB_DEMOS_DIR),
        "kb_demos_ready": kb_viewer.is_file(),
        "kb_skill": "knowledge_base/12_temporal_desmear/SKILL.md",
        "systems": systems_out,
        "missing": sorted({m for s in systems_out for m in s["missing"]}),
        "paths": {k: str(v) for k, v in comps.items()},
    }


def _probe_video(path: Path) -> dict[str, Any]:
    proc = subprocess.run(
        [str(FFPROBE), "-v", "error", "-show_streams", "-count_frames", "-of", "json", str(path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )
    info = json.loads(proc.stdout or "{}")
    streams = info.get("streams") or []
    vs = next((s for s in streams if s.get("codec_type") == "video"), None)
    if vs is None:
        raise ValueError(f"No video stream found in {path}")
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    nb_raw = vs.get("nb_read_frames") or vs.get("nb_frames") or "0"
    nb_frames = int(nb_raw) if str(nb_raw).isdigit() else 0
    if nb_frames <= 0:
        dur = float(vs.get("duration") or 0.0)
        nb_frames = max(1, int(round(dur * 24.0)))
    fps_raw = str(vs.get("avg_frame_rate") or vs.get("r_frame_rate") or "24/1")
    if "/" in fps_raw:
        num, den = fps_raw.split("/", 1)
        fps = float(num) / max(float(den), 1e-6)
    else:
        fps = float(fps_raw)
    return {
        "width": int(vs["width"]),
        "height": int(vs["height"]),
        "nb_frames": nb_frames,
        "fps": fps,
        "has_audio": has_audio,
    }


def _read_safetensors_shape(path: Path) -> tuple[int, ...] | None:
    """Pure-stdlib safetensors header probe returning shape of video/latent/samples tensor."""
    try:
        with path.open("rb") as fh:
            raw_len = fh.read(8)
            if len(raw_len) != 8:
                return None
            hlen = struct.unpack("<Q", raw_len)[0]
            if hlen <= 0 or hlen > 64 * 1024 * 1024:
                return None
            header = json.loads(fh.read(hlen).decode("utf-8"))
        for key in ("video", "latent", "samples"):
            meta = header.get(key)
            if isinstance(meta, dict) and isinstance(meta.get("shape"), list):
                sh = tuple(int(x) for x in meta["shape"])
                return sh[1:] if len(sh) == 5 and sh[0] == 1 else sh
    except (OSError, ValueError, json.JSONDecodeError, struct.error):
        return None
    return None


def _latent_matches(path: Path, n_pad: int, width: int, height: int) -> bool:
    if not path.is_file():
        return False
    sh = _read_safetensors_shape(path)
    if sh is None or len(sh) != 4:
        return False
    exp = (24, latent_t_for_frames(n_pad), height // 16, width // 16)
    return sh == exp


def _find_matching_latent(input_video: Path, explicit_latent: Path | None, n_pad: int, width: int, height: int) -> Path | None:
    candidates: list[Path] = []
    if explicit_latent is not None:
        if _latent_matches(explicit_latent, n_pad, width, height):
            return explicit_latent
        print(
            f"[desmear] NOTE: explicit latent {explicit_latent} does not match "
            f"[24, {latent_t_for_frames(n_pad)}, {height // 16}, {width // 16}]; will auto-encode.",
            flush=True,
        )
    candidates.append(input_video.with_suffix(".safetensors"))
    candidates.append(input_video.parent / "draft.safetensors")
    if input_video.stem.endswith("_draft"):
        candidates.append(input_video.with_name(input_video.stem[:-6] + ".safetensors"))
    for cand in candidates:
        if _latent_matches(cand, n_pad, width, height):
            return cand
    return None


def _run_cmd(cmd: list[str], *, env: dict[str, str] | None = None, log_lines: list[str] | None = None) -> tuple[int, list[str]]:
    print("[desmear:cmd]", " ".join(cmd), flush=True)
    proc = subprocess.run(
        cmd,
        env=env or _runtime_env(),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0,
    )
    out_lines = (proc.stdout or "").splitlines() + (proc.stderr or "").splitlines()
    if log_lines is not None:
        log_lines.extend(out_lines)
    if proc.returncode != 0:
        tail = "\n".join(out_lines[-30:])
        raise RuntimeError(f"Command failed (rc={proc.returncode}): {' '.join(cmd)}\n{tail}")
    return proc.returncode, out_lines


def _encode_video_latent(video_mp4: Path, out_lat: Path, *, device: int = 0) -> None:
    cmd = [
        str(BIN_RETIME), "encode", str(video_mp4),
        "-o", str(out_lat),
        "--video-vae", str(VIDEO_VAE),
        "--device", str(device),
        "--vram-budget", os.environ.get("TELA_VRAM_BUDGET", "18gb"),
    ]
    _run_cmd(cmd)


def _stage_input_mp4(
    src_mp4: Path,
    dst_mp4: Path,
    *,
    width: int,
    height: int,
    target_w: int,
    target_h: int,
    n_orig: int,
    n_pad: int,
    fps: float,
    has_audio: bool,
) -> None:
    vf_parts: list[str] = []
    if (width, height) != (target_w, target_h):
        vf_parts.append(f"scale={target_w}:{target_h}:flags=lanczos")
    if abs(fps - 24.0) > 0.05:
        vf_parts.append("fps=24")
    if n_pad > n_orig:
        pad_s = (n_pad - n_orig + 2) / 24.0
        vf_parts.append(f"tpad=stop_mode=clone:stop_duration={pad_s:.4f}")
    cmd = [str(FFMPEG), "-nostdin", "-v", "error", "-y", "-i", str(src_mp4)]
    if vf_parts:
        cmd.extend(["-vf", ",".join(vf_parts)])
    if has_audio and n_pad > n_orig:
        cmd.extend(["-af", "apad"])
    cmd.extend([
        "-r", "24",
        "-frames:v", str(n_pad),
        "-c:v", "libx264", "-crf", "0", "-preset", "ultrafast", "-pix_fmt", "yuv444p",
    ])
    if has_audio:
        cmd.extend(["-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"])
    else:
        cmd.append("-an")
    cmd.append(str(dst_mp4))
    _run_cmd(cmd)


def _trim_and_publish(
    src_video: Path,
    audio_src: Path,
    out_mp4: Path,
    *,
    n_orig: int,
    keep_audio: bool,
    has_audio: bool,
    use_src_video_audio: bool = False,
) -> None:
    out_mp4.parent.mkdir(parents=True, exist_ok=True)
    cmd = [str(FFMPEG), "-nostdin", "-v", "error", "-y", "-i", str(src_video)]
    if keep_audio and use_src_video_audio:
        cmd.extend(["-map", "0:v:0", "-map", "0:a:0?"])
    elif keep_audio and has_audio:
        cmd.extend(["-i", str(audio_src), "-map", "0:v:0", "-map", "1:a:0"])
    else:
        cmd.extend(["-map", "0:v:0"])
    cmd.extend([
        "-r", "24",
        "-frames:v", str(n_orig),
        "-c:v", "libx264", "-crf", "12", "-preset", "slow", "-pix_fmt", "yuv420p",
        "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
        "-movflags", "+faststart",
    ])
    if keep_audio and (use_src_video_audio or has_audio):
        cmd.extend(["-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.append("-an")
    cmd.append(str(out_mp4))
    _run_cmd(cmd)


def _make_compare_mp4(before_mp4: Path, after_mp4: Path, out_compare: Path, *, n_orig: int, has_audio: bool) -> None:
    out_compare.parent.mkdir(parents=True, exist_ok=True)
    fc = "[0:v]setpts=PTS-STARTPTS[v0];[1:v]setpts=PTS-STARTPTS[v1];[v0][v1]hstack=inputs=2[v]"
    cmd = [
        str(FFMPEG), "-nostdin", "-v", "error", "-y",
        "-i", str(before_mp4), "-i", str(after_mp4),
        "-filter_complex", fc,
        "-map", "[v]",
    ]
    if has_audio:
        cmd.extend(["-map", "0:a:0?", "-c:a", "aac", "-b:a", "192k"])
    else:
        cmd.append("-an")
    cmd.extend([
        "-r", "24", "-frames:v", str(n_orig),
        "-c:v", "libx264", "-crf", "16", "-preset", "fast", "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        str(out_compare),
    ])
    _run_cmd(cmd)


def _emit_draft_bundle(
    bundle_dir: Path,
    *,
    video_mp4: Path,
    latent_path: Path,
    prompt_text: str,
    refs: list[Path],
    ref_image_size: str,
    target_w: int,
    target_h: int,
    n_orig: int,
    seed: int,
) -> None:
    inputs_dir = bundle_dir / "inputs"
    inputs_dir.mkdir(parents=True, exist_ok=True)
    dst_mp4 = bundle_dir / "draft.mp4"
    dst_lat = bundle_dir / "draft.safetensors"
    shutil.copy2(video_mp4, dst_mp4)
    shutil.copy2(latent_path, dst_lat)
    prompt_file = inputs_dir / "prompt.txt"
    prompt_file.write_text(prompt_text.strip() + "\n", encoding="utf-8", newline="\n")

    ref_entries: list[dict[str, str]] = []
    for idx, rf in enumerate(refs, 1):
        name = f"ref_{idx:02d}{rf.suffix.lower() or '.png'}"
        dst_rf = inputs_dir / name
        shutil.copy2(rf, dst_rf)
        ref_entries.append({"file": name, "sha256": _sha256_file(dst_rf), "size_mode": ref_image_size})

    manifest = {
        "schema": "tela.desmear.bundle/1",
        "draft_size": f"{target_w}x{target_h}",
        "output_size": f"{target_w * 2}x{target_h * 2}",
        "frames": n_orig,
        "fps": 24,
        "draft_seed": str(seed),
        "ref_image_size": ref_image_size,
        "prompt_sha256": _sha256_file(prompt_file),
        "latent_sha256": _sha256_file(dst_lat),
        "references": ref_entries,
    }
    (bundle_dir / "workflow.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")


def run_temporal_desmear(
    *,
    input_video: Path,
    output_video: Path,
    system_id: str = DEFAULT_SYSTEM,
    latent_path: Path | None = None,
    prompt_text: str = "",
    prompt_file: Path | None = None,
    refs: list[Path] | None = None,
    ref_image_size: str = "comfy_max",
    seed: int = 24124,
    keep_audio: bool = True,
    save_compare: bool = False,
    save_latent: Path | None = None,
    emit_bundle: Path | None = None,
    work_dir: Path | None = None,
    device: int = 0,
    # HyRo34 V3 knobs
    hyro_preset: str = "",
    hyro_mode: str = "auto_adaptive_4x",
    hyro_pass2: str = "distilled_2step",
    max_avg_dilation: float | None = None,
    freeze_1x: int = -1,
    # De-RoPE knobs
    derope_profile: str = "",
    oracle_preset: str = "balanced",
    oracle_mode: str = "value_d3",
    inject: float = 0.48,
    d_max: int = 4,
    audio_output: str = "pass1",
    allow_long: bool = True,
    # ReTime knobs
    retime_preset: str = "",
    post_mode: str = "",
    denoise: float = 0.60,
    commit: int = 4,
    before: int = 2,
    after: int = 2,
    preserve_first: bool = True,
    # Chrono Trigger & LMS Chrono standard workflow knobs
    chrono_mode: str = "dilate",
    chrono_inject: float = 0.36,
    chrono_retime_boost: float = 0.40,
    lms_preset: str = "ours_taomate_ref",
    post_lms: str = "off",
    post_lms_chrono: bool = False,
    post_lms_prompt_preset: str = "author_photo",
    post_lms_audio_mode: str = "auto",
    dry_run: bool = False,
) -> dict[str, Any]:
    t_start = time.perf_counter()
    spec = get_system(system_id)
    method = spec["method"]
    src_mp4 = Path(input_video)
    out_mp4 = Path(output_video)
    if not src_mp4.is_file():
        raise FileNotFoundError(f"Input video not found: {src_mp4}")

    info = _probe_video(src_mp4)
    w, h = info["width"], info["height"]
    target_w, target_h = round32(w), round32(h)
    n_orig = info["nb_frames"]
    n_pad = padded_h3_frames(n_orig)
    has_audio = bool(info["has_audio"])

    wdir = Path(work_dir) if work_dir is not None else TEMP_DIR / f"desmear_{out_mp4.stem}_{int(time.time())}"
    wdir.mkdir(parents=True, exist_ok=True)

    # Resolve prompt
    final_prompt = prompt_text.strip()
    if not final_prompt and prompt_file is not None and Path(prompt_file).is_file():
        final_prompt = Path(prompt_file).read_text(encoding="utf-8-sig").strip()
    if not final_prompt:
        final_prompt = (
            "Preserve the exact characters, clothing, setting, camera framing, lighting, and palette "
            "from the input video and reference images. Render crisp motion details and sharp contours "
            "with zero temporal smear or ghosting."
        )
    pf = wdir / "prompt.txt"
    pf.write_text(final_prompt + "\n", encoding="utf-8", newline="\n")

    ref_list = [Path(r) for r in (refs or []) if str(r).strip()]
    for rf in ref_list:
        if not rf.is_file():
            raise FileNotFoundError(f"Reference image not found: {rf}")

    needs_pad = (n_pad != n_orig) or (w, h) != (target_w, target_h) or abs(info["fps"] - 24.0) > 0.05
    staged_mp4 = wdir / "staged_input.mp4" if needs_pad else src_mp4

    resolved_latent: Path | None = None
    auto_encode_needed = False
    if method in ("hyro", "derope"):
        if not needs_pad:
            resolved_latent = _find_matching_latent(src_mp4, latent_path, n_pad, target_w, target_h)
        if resolved_latent is None:
            resolved_latent = wdir / "auto_encoded_latent.safetensors"
            auto_encode_needed = True

    lms_preset_norm = str(lms_preset or "ours_taomate_ref").strip().lower()
    if lms_preset_norm not in ("ours_taomate_ref", "author_lms", "author_lms_13"):
        raise ValueError(f"Unsupported lms_preset: {lms_preset!r}")

    post_lms_norm = str(post_lms or "off").strip().lower()
    if post_lms_norm not in ("off", "ours_taomate_ref", "author_lms", "author_lms_13"):
        raise ValueError(f"Unsupported post_lms preset: {post_lms!r}")
    eff_post_lms_chrono = bool(post_lms_chrono)

    if method == "lms_chrono":
        post_lms_norm = "off"
        eff_post_lms_chrono = False
    elif method == "chrono_hq":
        post_lms_norm = lms_preset_norm
        eff_post_lms_chrono = True

    lms_script = TOOLS_DIR / "h3_lms_restore.py"
    if method in ("lms_chrono", "chrono_hq") or post_lms_norm != "off":
        for req_p in (REF2VA_CKPT, LMS_LORA, TAOMATE_LORA, lms_script):
            if not req_p.is_file():
                raise FileNotFoundError(f"Missing LMS asset for {method}/{post_lms_norm}: {req_p}")

    def _build_lms_cmd(src_p: Path, dst_p: Path, *, preset_val: str, chrono_flag: bool, lat_out: Path | None) -> list[str]:
        cmd_l = [
            str(REGEN_PYTHON), "-B", "-u", "-X", "utf8", str(lms_script),
            "--models", str(BASE_MODELS),
            "--bin", str(BIN_DIR),
            "--preset", preset_val,
            "--prompt-preset", post_lms_prompt_preset,
            "--audio-mode", post_lms_audio_mode,
            "--input", str(src_p),
            "--output", str(dst_p),
            "--seed", str(seed),
            "--device", str(device),
            "--export-crf", "16",
        ]
        if chrono_flag:
            cmd_l.extend(["--chrono-trigger", "--chrono-retime-boost", f"{float(chrono_retime_boost):.4f}"])
        if lat_out is not None:
            cmd_l.extend(["--save-latent", str(lat_out)])
        if preset_val == "ours_taomate_ref":
            cmd_l.extend(["--scene-prompt-file", str(pf)])
            if ref_list:
                cmd_l.extend(["--ref-image-size", ref_image_size])
                for rf in ref_list:
                    cmd_l.extend(["--ref", str(rf)])
        return cmd_l

    port_out = wdir / f"port_{method}"
    planned_post_lms_cmd: list[str] = []
    lms_saved_latent: Path | None = None
    if method == "lms_chrono":
        port_out.mkdir(parents=True, exist_ok=True)
        if save_latent is not None:
            lms_saved_latent = Path(save_latent)
        elif emit_bundle is not None:
            lms_saved_latent = wdir / "post_lms_latent.safetensors"
        port_cmd = _build_lms_cmd(
            staged_mp4,
            port_out / "final.mp4",
            preset_val=lms_preset_norm,
            chrono_flag=True,
            lat_out=lms_saved_latent,
        )
    elif method in ("chrono", "chrono_hq"):
        eff_ref_size = "h3_1_5mp" if ref_image_size == "comfy_max" else ref_image_size
        port_cmd = [
            str(REGEN_PYTHON), "-B", "-u", "-X", "utf8", str(PORTS_DIR / "chrono_port.py"),
            "--video", str(staged_mp4),
            "--prompt", str(pf),
            "--width", str(target_w),
            "--height", str(target_h),
            "--out-dir", str(port_out),
            "--mode", chrono_mode,
            "--inject", f"{float(chrono_inject):.4f}",
            "--retime-boost", f"{float(chrono_retime_boost):.4f}",
            "--ref-image-size", eff_ref_size,
            "--seed", str(seed),
        ]
        if latent_path is not None and Path(latent_path).is_file():
            port_cmd.extend(["--latent", str(latent_path)])
        for rf in ref_list:
            port_cmd.extend(["--ref", str(rf)])
        if post_lms_norm != "off":
            lat_plan = Path(save_latent) if save_latent is not None else ((wdir / "post_lms_latent.safetensors") if emit_bundle is not None else None)
            planned_post_lms_cmd = _build_lms_cmd(
                out_mp4.with_name(f"{out_mp4.stem}_pre_lms.mp4"),
                out_mp4,
                preset_val=post_lms_norm,
                chrono_flag=eff_post_lms_chrono,
                lat_out=lat_plan,
            )
    elif method == "hyro":
        eff_preset = hyro_preset or spec.get("preset", "author_ultra_v2")
        port_cmd = [
            str(REGEN_PYTHON), "-B", "-u", "-X", "utf8", str(PORTS_DIR / "hyro_port.py"),
            "--latent", str(resolved_latent),
            "--video", str(staged_mp4),
            "--prompt", str(pf),
            "--width", str(target_w),
            "--height", str(target_h),
            "--out-dir", str(port_out),
            "--preset", eff_preset,
            "--mode", hyro_mode,
            "--pass2", hyro_pass2,
            "--ref-image-size", ref_image_size,
            "--seed", str(seed),
            "--freeze-1x", str(int(freeze_1x)),
        ]
        if max_avg_dilation is not None:
            port_cmd.extend(["--max-avg-dilation", f"{float(max_avg_dilation):.3f}"])
        for rf in ref_list:
            port_cmd.extend(["--ref", str(rf)])
    elif method == "derope":
        eff_profile = derope_profile or spec.get("profile", "author_pika")
        port_cmd = [
            str(REGEN_PYTHON), "-B", "-u", "-X", "utf8", str(PORTS_DIR / "derope_port.py"),
            "--latent", str(resolved_latent),
            "--video", str(staged_mp4),
            "--prompt", str(pf),
            "--width", str(target_w),
            "--height", str(target_h),
            "--out-dir", str(port_out),
            "--profile", eff_profile,
            "--preset", oracle_preset,
            "--profile-mode", oracle_mode,
            "--inject", f"{float(inject):.4f}",
            "--d-max", str(int(d_max)),
            "--audio-output", audio_output,
            "--ref-image-size", ref_image_size,
            "--seed", str(seed),
        ]
        if allow_long:
            port_cmd.append("--allow-long")
        for rf in ref_list:
            port_cmd.extend(["--ref", str(rf)])
    else:
        eff_preset = retime_preset or spec.get("preset", "author_pika")
        eff_post = post_mode or spec.get("post_mode", "vae_roundtrip")
        port_cmd = [
            str(REGEN_PYTHON), "-B", "-u", "-X", "utf8", str(PORTS_DIR / "retime_port.py"),
            "--video", str(staged_mp4),
            "--prompt", str(pf),
            "--width", str(target_w),
            "--height", str(target_h),
            "--out-dir", str(port_out),
            "--preset", eff_preset,
            "--post-mode", eff_post,
            "--denoise", f"{float(denoise):.4f}",
            "--commit", str(int(commit)),
            "--before", str(int(before)),
            "--after", str(int(after)),
            "--preserve-first", "1" if preserve_first else "0",
            "--ref-image-size", ref_image_size,
            "--seed", str(seed),
        ]
        if eff_post == "raw":
            port_cmd.extend(["--skip-stabilize", "--skip-roundtrip"])
        elif eff_post == "vae_roundtrip":
            port_cmd.append("--skip-stabilize")
        for rf in ref_list:
            port_cmd.extend(["--ref", str(rf)])

    plan_info: dict[str, Any] = {
        "system": spec["id"],
        "tier": spec["tier"],
        "method": method,
        "commercial_ok": spec["commercial_ok"],
        "license": spec["license"],
        "warnings": list(spec.get("warnings") or []),
        "input_video": str(src_mp4),
        "output_video": str(out_mp4),
        "source_size": f"{w}x{h}",
        "target_size": f"{target_w}x{target_h}",
        "orig_frames": n_orig,
        "padded_frames": n_pad,
        "needs_pad": needs_pad,
        "has_audio": has_audio,
        "latent_path": str(resolved_latent) if resolved_latent is not None else "",
        "auto_encode_latent": auto_encode_needed,
        "refs_count": len(ref_list),
        "ref_image_size": ref_image_size,
        "lms_preset": lms_preset_norm,
        "post_lms": post_lms_norm,
        "post_lms_chrono": eff_post_lms_chrono,
        "post_lms_prompt_preset": post_lms_prompt_preset,
        "post_lms_audio_mode": post_lms_audio_mode,
        "port_cmd": port_cmd,
        **({"post_lms_cmd": planned_post_lms_cmd} if planned_post_lms_cmd else {}),
    }
    if dry_run:
        plan_info["dry_run"] = True
        return plan_info

    # Stage & encode if needed
    log_lines: list[str] = []
    if needs_pad:
        _stage_input_mp4(
            src_mp4, staged_mp4,
            width=w, height=h, target_w=target_w, target_h=target_h,
            n_orig=n_orig, n_pad=n_pad, fps=info["fps"], has_audio=has_audio,
        )
    if auto_encode_needed and resolved_latent is not None:
        _encode_video_latent(staged_mp4, resolved_latent, device=device)

    if method == "lms_chrono":
        raw_target = port_out / "final.mp4"
        if raw_target.exists():
            raw_target.unlink()
        if lms_saved_latent is not None and lms_saved_latent.exists():
            lms_saved_latent.unlink()
    _run_cmd(port_cmd, log_lines=log_lines)
    raw_final = port_out / "final.mp4"
    if not raw_final.is_file():
        raise FileNotFoundError(f"Expected port output missing: {raw_final}")

    use_port_audio = (method == "derope" and audio_output == "seeded_foley")
    desmear_target = out_mp4.with_name(f"{out_mp4.stem}_pre_lms.mp4") if post_lms_norm != "off" else out_mp4
    if needs_pad or (not has_audio) or (not keep_audio):
        _trim_and_publish(
            raw_final, src_mp4, desmear_target,
            n_orig=n_orig, keep_audio=keep_audio, has_audio=has_audio,
            use_src_video_audio=use_port_audio,
        )
    else:
        desmear_target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(raw_final, desmear_target)

    extra_outputs: dict[str, str] = {}
    if post_lms_norm != "off":
        extra_outputs["pre_lms_video"] = str(desmear_target)
        out_mp4.parent.mkdir(parents=True, exist_ok=True)
        if out_mp4.exists():
            out_mp4.unlink()
        if save_latent is not None:
            lms_saved_latent = Path(save_latent)
            if lms_saved_latent.exists():
                lms_saved_latent.unlink()
        elif emit_bundle is not None:
            lms_saved_latent = wdir / "post_lms_latent.safetensors"
            if lms_saved_latent.exists():
                lms_saved_latent.unlink()
        lms_cmd = _build_lms_cmd(
            desmear_target,
            out_mp4,
            preset_val=post_lms_norm,
            chrono_flag=eff_post_lms_chrono,
            lat_out=lms_saved_latent,
        )
        _run_cmd(lms_cmd, log_lines=log_lines)
        if not out_mp4.is_file():
            raise FileNotFoundError(f"Expected post-LMS output missing: {out_mp4}")

    if method == "retime":
        for key, fname in (("raw_video", "final_raw_perframe.mp4"), ("flow_video", "final_flow_bilateral.mp4"), ("roundtrip_video", "final_vae_roundtrip.mp4")):
            cand = port_out / fname
            if cand.is_file():
                dst = out_mp4.with_name(f"{out_mp4.stem}_{key}.mp4")
                if needs_pad:
                    _trim_and_publish(cand, src_mp4, dst, n_orig=n_orig, keep_audio=keep_audio, has_audio=has_audio)
                else:
                    shutil.copy2(cand, dst)
                extra_outputs[key] = str(dst)

    compare_mp4 = None
    if save_compare:
        compare_mp4 = out_mp4.with_name(f"{out_mp4.stem}_compare.mp4")
        before_cmp = staged_mp4 if (w, h) == (target_w, target_h) else src_mp4
        _make_compare_mp4(before_cmp, out_mp4, compare_mp4, n_orig=n_orig, has_audio=keep_audio and has_audio)
        extra_outputs["compare_video"] = str(compare_mp4)

    # Optional latent export / DRAFT_BUNDLE for downstream 2K Tessera HQ6
    out_lat_for_bundle: Path | None = None
    if save_latent is not None:
        if lms_saved_latent is not None and lms_saved_latent.is_file():
            out_lat_for_bundle = lms_saved_latent
        else:
            _encode_video_latent(out_mp4 if post_lms_norm != "off" else raw_final, Path(save_latent), device=device)
            out_lat_for_bundle = Path(save_latent)
        extra_outputs["latent"] = str(save_latent)
    if emit_bundle is not None:
        bdir = Path(emit_bundle)
        if out_lat_for_bundle is None:
            rt_cand = port_out / "retime_roundtrip_latent.safetensors"
            if lms_saved_latent is not None and lms_saved_latent.is_file():
                out_lat_for_bundle = lms_saved_latent
            elif method == "retime" and post_mode in ("", "vae_roundtrip") and rt_cand.is_file() and _latent_matches(rt_cand, n_pad, target_w, target_h):
                out_lat_for_bundle = rt_cand
            else:
                out_lat_for_bundle = wdir / "output_encoded_latent.safetensors"
                _encode_video_latent(out_mp4 if post_lms_norm != "off" else raw_final, out_lat_for_bundle, device=device)
        _emit_draft_bundle(
            bdir,
            video_mp4=out_mp4,
            latent_path=out_lat_for_bundle,
            prompt_text=final_prompt,
            refs=ref_list,
            ref_image_size=ref_image_size,
            target_w=target_w,
            target_h=target_h,
            n_orig=n_orig,
            seed=seed,
        )
        extra_outputs["bundle"] = str(bdir)

    perf_lines = [ln for ln in log_lines if ln.startswith("[tela:perf") or ln.startswith("[hyro]") or ln.startswith("[derope]") or ln.startswith("[retime]") or ln.startswith("[chrono")]
    report = {
        **plan_info,
        "ok": True,
        "elapsed_s": round(time.perf_counter() - t_start, 2),
        "outputs": extra_outputs,
        "compare_mp4": str(compare_mp4) if compare_mp4 else "",
        "telemetry": perf_lines[-30:],
        "port_run_json": str(port_out / "run.json") if (port_out / "run.json").is_file() else "",
    }
    report_path = out_mp4.with_suffix(".report.json")
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    report["report_json"] = str(report_path)
    return report


def _build_cli() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="Unified Skill #12 temporal de-smear runner (no ComfyUI).")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_st = sub.add_parser("status", help="Check installed binaries, weights, and KB demo archive.")
    p_st.add_argument("--json", action="store_true")

    p_ls = sub.add_parser("systems", help="List available temporal de-smear presets in escalation order.")
    p_ls.add_argument("--json", action="store_true")

    p_run = sub.add_parser("run", help="Run a temporal de-smear system on an MP4 (+ optional latent/refs).")
    p_run.add_argument("--input", required=True, type=Path)
    p_run.add_argument("--output", required=True, type=Path)
    p_run.add_argument("--system", default=DEFAULT_SYSTEM, choices=list(_SYSTEM_BY_ID))
    p_run.add_argument("--latent", type=Path, default=None)
    p_run.add_argument("--prompt", default="")
    p_run.add_argument("--prompt-file", type=Path, default=None)
    p_run.add_argument("--ref", action="append", type=Path, default=[])
    p_run.add_argument("--ref-image-size", default="comfy_max")
    p_run.add_argument("--seed", type=int, default=24124)
    p_run.add_argument("--device", type=int, default=0)
    p_run.add_argument("--no-audio", action="store_true")
    p_run.add_argument("--save-compare", action="store_true")
    p_run.add_argument("--save-latent", type=Path, default=None)
    p_run.add_argument("--emit-bundle", type=Path, default=None)
    p_run.add_argument("--work-dir", type=Path, default=None)
    # HyRo knobs
    p_run.add_argument("--hyro-preset", default="")
    p_run.add_argument("--hyro-mode", default="auto_adaptive_4x")
    p_run.add_argument("--hyro-pass2", default="distilled_2step")
    p_run.add_argument("--max-avg-dilation", type=float, default=None)
    p_run.add_argument("--freeze-1x", type=int, choices=(-1, 0, 1), default=-1)
    # De-RoPE knobs
    p_run.add_argument("--derope-profile", default="")
    p_run.add_argument("--oracle-preset", default="balanced")
    p_run.add_argument("--oracle-mode", default="value_d3")
    p_run.add_argument("--inject", type=float, default=0.48)
    p_run.add_argument("--d-max", type=int, default=4)
    p_run.add_argument("--audio-output", choices=("pass1", "seeded_foley"), default="pass1")
    p_run.add_argument("--no-allow-long", action="store_true")
    # ReTime knobs
    p_run.add_argument("--retime-preset", default="")
    p_run.add_argument("--post-mode", default="")
    p_run.add_argument("--denoise", type=float, default=0.60)
    p_run.add_argument("--commit", type=int, default=4)
    p_run.add_argument("--before", type=int, default=2)
    p_run.add_argument("--after", type=int, default=2)
    p_run.add_argument("--no-preserve-first", action="store_true")
    # Chrono Trigger & LMS Chrono standard workflow knobs
    p_run.add_argument("--chrono-mode", default="dilate", choices=("dilate", "burst", "vargrid"))
    p_run.add_argument("--chrono-inject", type=float, default=0.36)
    p_run.add_argument("--chrono-retime-boost", type=float, default=0.40)
    p_run.add_argument("--lms-preset", default="ours_taomate_ref", choices=("ours_taomate_ref", "author_lms", "author_lms_13"))
    p_run.add_argument("--post-lms", default="off", choices=("off", "ours_taomate_ref", "author_lms", "author_lms_13"))
    p_run.add_argument("--post-lms-chrono", action="store_true", help="Run Chrono Trigger inside the post-LMS pass.")
    p_run.add_argument(
        "--post-lms-prompt-preset",
        default="author_photo",
        choices=("author_photo", "cartoon_2d", "stylized_3d", "neutral_preserve", "preserve_dialogue"),
    )
    p_run.add_argument("--post-lms-audio-mode", default="auto", choices=("auto", "input", "none", "generate"))
    p_run.add_argument("--dry-run", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    ap = _build_cli()
    args = ap.parse_args(argv)
    if args.cmd == "status":
        h = check_temporal_desmear_health()
        if args.json:
            print(json.dumps(h, ensure_ascii=False, indent=2))
        else:
            print(f"Temporal De-Smear ok={h['ok']} all_ready={h['all_ready']} kb_demos_ready={h['kb_demos_ready']}")
            for s in h["systems"]:
                print(f"  [{'OK' if s['ready'] else 'MISSING'}] T{s['tier']} {s['id']}: {s['title']}")
        return 0 if h["ok"] else 1
    if args.cmd == "systems":
        out = {"default_system": DEFAULT_SYSTEM, "escalation_policy": ESCALATION_POLICY_RU, "systems": list_systems()}
        if args.json:
            print(json.dumps(out, ensure_ascii=False, indent=2))
        else:
            for s in out["systems"]:
                print(f"T{s['tier']} {s['id']} ({s['est_time_5s']}): {s['title']}")
        return 0
    report = run_temporal_desmear(
        input_video=args.input,
        output_video=args.output,
        system_id=args.system,
        latent_path=args.latent,
        prompt_text=args.prompt,
        prompt_file=args.prompt_file,
        refs=args.ref,
        ref_image_size=args.ref_image_size,
        seed=args.seed,
        keep_audio=not args.no_audio,
        save_compare=args.save_compare,
        save_latent=args.save_latent,
        emit_bundle=args.emit_bundle,
        work_dir=args.work_dir,
        device=args.device,
        hyro_preset=args.hyro_preset,
        hyro_mode=args.hyro_mode,
        hyro_pass2=args.hyro_pass2,
        max_avg_dilation=args.max_avg_dilation,
        freeze_1x=args.freeze_1x,
        derope_profile=args.derope_profile,
        oracle_preset=args.oracle_preset,
        oracle_mode=args.oracle_mode,
        inject=args.inject,
        d_max=args.d_max,
        audio_output=args.audio_output,
        allow_long=not args.no_allow_long,
        retime_preset=args.retime_preset,
        post_mode=args.post_mode,
        denoise=args.denoise,
        commit=args.commit,
        before=args.before,
        after=args.after,
        preserve_first=not args.no_preserve_first,
        chrono_mode=args.chrono_mode,
        chrono_inject=args.chrono_inject,
        chrono_retime_boost=args.chrono_retime_boost,
        lms_preset=args.lms_preset,
        post_lms=args.post_lms,
        post_lms_chrono=args.post_lms_chrono,
        post_lms_prompt_preset=args.post_lms_prompt_preset,
        post_lms_audio_mode=args.post_lms_audio_mode,
        dry_run=args.dry_run,
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
