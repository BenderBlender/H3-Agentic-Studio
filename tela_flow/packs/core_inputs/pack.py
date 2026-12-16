"""Core input & multimodal asset nodes pack (`input.prompt`, `input.references`, `input.videos`, `input.audio`, `input.image`, `input.load_video`, `input.load_draft_bundle`)."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from tela_flow.contracts import (
    NodeSpec,
    PORT_AUDIO,
    PORT_DRAFT_BUNDLE,
    PORT_IMAGE,
    PORT_IMAGES,
    PORT_PROMPT,
    PORT_VIDEO,
    PORT_VIDEOS,
    PackManifest,
    PortSpec,
    WidgetSpec,
)
from tela_flow.pack_helpers import (
    AUDIO_EXTENSIONS,
    IMAGE_EXTENSIONS,
    VIDEO_EXTENSIONS,
    is_authorized_media_path,
    is_valid_audio_file,
    is_valid_video_file,
    probe_image_dimensions,
    read_bundle_info,
    resolve_media_items,
    sha256_file,
)
from tela_flow.status import make_feature


def _compile_prompt(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    text = (params.get("text") or "").strip()
    errs = [] if text else ["Промт пустой"]
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return {
        "effective": {"text": text, "text_sha256": digest},
        "outputs_preview": {"text": {"text": text, "sha256": digest}},
        "features": [
            make_feature(
                "prompt",
                f"Промт: {len(text)} симв." if text else "Промт: пусто",
                "on" if text else "missing",
                available=bool(text),
            ),
        ],
        "errors": errs,
    }


def _exec_prompt(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    text = (params.get("text") or "").strip()
    if not text:
        raise ValueError("Промт не может быть пустым")
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    pfile = ctx.artifacts_dir / f"{ctx.node_id}_{digest[:10]}.prompt.txt"
    if not pfile.is_file():
        pfile.write_text(text + "\n", encoding="utf-8")
    return {
        "effective": {"text": text, "text_sha256": digest},
        "outputs": {
            "text": {
                "text": text,
                "path": str(pfile),
                "sha256": digest,
                "text_sha256": digest,
                "file_sha256": sha256_file(pfile),
            }
        },
    }


def _compile_refs(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    restrict = bool((ctx.get("runtime") or {}).get("restrict_media_roots"))
    fast_preview = bool(ctx.get("fast_preview", False))
    resolved, errs = resolve_media_items(
        params.get("files") or [],
        ctx.get("session_dir", ""),
        restrict_roots=restrict,
        allowed_exts=IMAGE_EXTENSIONS,
        fast_preview=fast_preview,
    )
    if len(resolved) > 9:
        errs.append("Open H3 / Tela поддерживает не более 9 референсов изображений (<Picture 1..9>)")
    n_prompt_only = sum(1 for r in resolved if r.get("prompt_only"))
    n_cropped = sum(1 for r in resolved if r.get("origin_file") or r.get("crop"))
    n_custom_size = sum(1 for r in resolved if str(r.get("ref_size") or "auto") not in ("", "auto"))
    features: list[dict[str, Any]] = [
        make_feature("refs", f"Картинки: {len(resolved)}/9", "on" if resolved else "off"),
    ]
    if n_prompt_only:
        features.append(make_feature(
            "prompt_only",
            f":prompt ({n_prompt_only})",
            "auto",
            reason="Передаются как текстовый якорь (:prompt) без VAE-инъекции изображения",
        ))
    if n_custom_size:
        features.append(make_feature(
            "ref_size",
            f"Размер: {n_custom_size} инд.",
            "on",
            reason="Для выбранных референсов задан индивидуальный режим разрешения (:max / :match / MP)",
        ))
    if n_cropped:
        features.append(make_feature("cropped", f"Кроп: {n_cropped}", "on"))
    return {
        "effective": {"count": len(resolved), "items": resolved},
        "outputs_preview": {"images": resolved},
        "features": features,
        "errors": errs,
    }


def _exec_refs(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    resolved, errs = resolve_media_items(
        params.get("files") or [],
        str(ctx.session_dir),
        restrict_roots=bool(getattr(ctx, "restrict_media_roots", False)),
        allowed_exts=IMAGE_EXTENSIONS,
        fast_preview=False,
    )
    if len(resolved) > 9:
        errs.append("Open H3 / Tela поддерживает не более 9 референсов изображений (<Picture 1..9>)")
    if errs:
        raise FileNotFoundError("; ".join(errs))
    return {"effective": {"count": len(resolved), "items": resolved}, "outputs": {"images": resolved}}


def _compile_videos(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    restrict = bool((ctx.get("runtime") or {}).get("restrict_media_roots"))
    fast_preview = bool(ctx.get("fast_preview", False))
    resolved, errs = resolve_media_items(
        params.get("files") or [],
        ctx.get("session_dir", ""),
        restrict_roots=restrict,
        allowed_exts=VIDEO_EXTENSIONS,
        require_video=not fast_preview,
        fast_preview=fast_preview,
    )
    if len(resolved) > 16:
        errs.append("Tela поддерживает не более 16 видео-референсов (<Video 1..16>)")
    n_prompt_only = sum(1 for v in resolved if v.get("prompt_only"))
    features = [
        make_feature("videos", f"Видео-рефы: {len(resolved)}/16", "on" if resolved else "off"),
    ]
    if n_prompt_only:
        features.append(make_feature(
            "prompt_only",
            f":prompt ({n_prompt_only})",
            "auto",
            reason="Видео идёт только в Qwen3-VL без VAE-латентов — опора на движение без переноса форм",
        ))
    return {
        "effective": {"count": len(resolved), "items": resolved},
        "outputs_preview": {"videos": resolved},
        "features": features,
        "errors": errs,
    }


def _exec_videos(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    resolved, errs = resolve_media_items(
        params.get("files") or [],
        str(ctx.session_dir),
        restrict_roots=bool(getattr(ctx, "restrict_media_roots", False)),
        allowed_exts=VIDEO_EXTENSIONS,
        require_video=True,
        fast_preview=False,
    )
    if len(resolved) > 16:
        errs.append("Tela поддерживает не более 16 видео-референсов (<Video 1..16>)")
    if errs:
        raise FileNotFoundError("; ".join(errs))
    return {"effective": {"count": len(resolved), "items": resolved}, "outputs": {"videos": resolved}}


def _compile_single_file(
    port_name: str,
    params: dict[str, Any],
    ctx: dict[str, Any],
    *,
    required_label: str,
    allowed_exts: frozenset[str],
    require_video: bool = False,
    require_audio: bool = False,
    probe_image: bool = False,
) -> dict[str, Any]:
    raw = str(params.get("file") or "").strip()
    sdir = Path(ctx["session_dir"]) if ctx.get("session_dir") else None
    restrict = bool((ctx.get("runtime") or {}).get("restrict_media_roots"))
    fast_preview = bool(ctx.get("fast_preview", False))
    p = Path(raw) if raw else None
    if p and not p.exists() and sdir is not None:
        cand = sdir / raw
        if cand.exists():
            p = cand
    if not raw or p is None or not p.is_file():
        return {
            "effective": {"path": raw},
            "features": [make_feature("media", f"{required_label}: не выбран", "missing", available=False)],
            "errors": [f"Файл не найден ({required_label}): {raw or '<пусто>'}"],
        }
    if p.suffix.lower() not in allowed_exts:
        return {
            "effective": {"path": raw},
            "features": [make_feature("media", f"Неверный формат ({p.suffix})", "incompatible")],
            "errors": [f"Неподдерживаемое расширение для {required_label}: {p.suffix or '<без расширения>'}"],
        }
    if restrict and not is_authorized_media_path(p, sdir):
        return {
            "effective": {"path": raw},
            "features": [make_feature("media", "Вне песочницы", "incompatible")],
            "errors": [f"Путь к {required_label} вне разрешённых каталогов медиа: {p}"],
        }
    if require_video and not fast_preview and not is_valid_video_file(p):
        return {
            "effective": {"path": raw},
            "features": [make_feature("media", f"Повреждён: {p.name}", "incompatible")],
            "errors": [f"Файл не является корректным видео ({required_label}): {p.name}"],
        }
    if require_audio and not fast_preview and not is_valid_audio_file(p):
        return {
            "effective": {"path": raw},
            "features": [make_feature("media", f"Повреждён: {p.name}", "incompatible")],
            "errors": [f"Файл не является корректным аудио ({required_label}): {p.name}"],
        }
    digest = "" if fast_preview else sha256_file(p)
    st = p.stat()
    out: dict[str, Any] = {
        "path": str(p),
        "abs_path": str(p.resolve()),
        "name": p.name,
        "sha256": digest,
        "bytes": st.st_size,
    }
    label_chip = p.name
    if probe_image:
        dims = probe_image_dimensions(p)
        if dims:
            out["width"], out["height"] = dims
            label_chip = f"{dims[0]}×{dims[1]}"
    return {
        "effective": out,
        "outputs_preview": {port_name: out},
        "features": [make_feature("media", label_chip, "on")],
        "errors": [],
    }


def _compile_image(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    return _compile_single_file(
        "image", params, ctx, required_label="изображение", allowed_exts=IMAGE_EXTENSIONS, probe_image=True
    )


def _exec_image(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    res = _compile_image(
        params,
        inputs,
        {"session_dir": str(ctx.session_dir), "runtime": {"restrict_media_roots": getattr(ctx, "restrict_media_roots", False)}, "fast_preview": False},
    )
    if res["errors"]:
        raise FileNotFoundError(res["errors"][0])
    return {"effective": res["effective"], "outputs": res["outputs_preview"]}


def _compile_video(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    return _compile_single_file(
        "video", params, ctx, required_label="видео", allowed_exts=VIDEO_EXTENSIONS, require_video=True
    )


def _exec_video(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    res = _compile_video(
        params,
        inputs,
        {"session_dir": str(ctx.session_dir), "runtime": {"restrict_media_roots": getattr(ctx, "restrict_media_roots", False)}, "fast_preview": False},
    )
    if res["errors"]:
        raise FileNotFoundError(res["errors"][0])
    return {"effective": res["effective"], "outputs": res["outputs_preview"]}


def _compile_audio(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    return _compile_single_file(
        "audio", params, ctx, required_label="аудио", allowed_exts=AUDIO_EXTENSIONS, require_audio=True
    )


def _exec_audio(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    res = _compile_audio(
        params,
        inputs,
        {"session_dir": str(ctx.session_dir), "runtime": {"restrict_media_roots": getattr(ctx, "restrict_media_roots", False)}, "fast_preview": False},
    )
    if res["errors"]:
        raise FileNotFoundError(res["errors"][0])
    return {"effective": res["effective"], "outputs": res["outputs_preview"]}


def _compile_load_bundle(params: dict[str, Any], inputs: dict[str, Any], ctx: dict[str, Any]) -> dict[str, Any]:
    raw = str(params.get("bundle_path") or "").strip()
    sdir = Path(ctx["session_dir"]) if ctx.get("session_dir") else None
    restrict = bool((ctx.get("runtime") or {}).get("restrict_media_roots"))
    fast_preview = bool(ctx.get("fast_preview", False))
    p = Path(raw) if raw else None
    if p and not p.exists() and sdir is not None:
        cand = sdir / raw
        if cand.exists():
            p = cand
    errs: list[str] = []
    if not raw or p is None or not p.is_dir():
        return {
            "effective": {"bundle_path": raw},
            "features": [make_feature("latent", "Бандл: не найден", "missing", available=False)],
            "errors": [f"Пакет .regenerate не найден: {raw or '<пусто>'}"],
        }
    if restrict and not is_authorized_media_path(p, sdir):
        return {
            "effective": {"bundle_path": raw},
            "features": [make_feature("latent", "Вне песочницы", "incompatible")],
            "errors": [f"Папка .regenerate вне разрешённых каталогов: {p}"],
        }
    info = read_bundle_info(p, skip_hash=fast_preview)
    if not info.get("has_manifest") or info.get("manifest_error"):
        errs.append(str(info.get("manifest_error") or f"Отсутствует workflow.json в {p}"))
    if not info.get("draft_mp4") or not Path(info["draft_mp4"]).is_file():
        errs.append(f"Отсутствует draft.mp4 в {p}")
    if not info.get("prompt_file"):
        errs.append(f"Отсутствует inputs/prompt.txt в {p}")
    elif info.get("prompt_sha_mismatch"):
        errs.append(f"Контрольная сумма inputs/prompt.txt не совпадает с workflow.json в {p}")
    if not info["latent_available"]:
        errs.append(f"Черновой латент (draft.safetensors) отсутствует или удалён в {p}")
    elif info.get("latent_sha_mismatch"):
        errs.append(f"Контрольная сумма draft.safetensors не совпадает с workflow.json в {p}")
    if info.get("missing_refs"):
        errs.append(f"Не найдены или повреждены референсы бандла: {', '.join(info['missing_refs'][:3])}")
    bundle_ok = not errs
    features = [
        make_feature(
            "latent",
            "Латент: готов" if (info["latent_available"] and bundle_ok) else ("Латент: ошибка" if info["latent_available"] else "Латент: удалён"),
            "on" if (info["latent_available"] and bundle_ok) else ("incompatible" if info["latent_available"] else "missing"),
            available=bool(info["latent_available"]),
        )
    ]
    draft_mp4_path = Path(str(info.get("draft_mp4") or ""))
    draft_mp4_sig = ""
    if info.get("draft_mp4") and draft_mp4_path.is_file():
        if bool(ctx.get("fast_preview")):
            st_dm = draft_mp4_path.stat()
            draft_mp4_sig = f"{st_dm.st_size}:{st_dm.st_mtime_ns}"
        else:
            draft_mp4_sig = sha256_file(draft_mp4_path)
    return {
        "effective": {
            "bundle_path": str(p),
            "latent_sha256": info["latent_sha256"],
            "prompt_sha256": info.get("prompt_sha256", ""),
            "ref_hashes": info.get("ref_hashes", []),
            "draft_mp4_sha256": draft_mp4_sig,
        },
        "outputs_preview": {"bundle": info, "video": {"path": info["draft_mp4"], "name": Path(info["draft_mp4"]).name, "sha256": draft_mp4_sig if not bool(ctx.get("fast_preview")) else ""} if info.get("draft_mp4") else {"pending": True}},
        "features": features,
        "errors": errs,
    }


def _exec_load_bundle(params: dict[str, Any], inputs: dict[str, Any], ctx: Any) -> dict[str, Any]:
    res = _compile_load_bundle(
        params,
        inputs,
        {"session_dir": str(ctx.session_dir), "runtime": {"restrict_media_roots": getattr(ctx, "restrict_media_roots", False)}, "fast_preview": False},
    )
    if res["errors"]:
        raise FileNotFoundError(res["errors"][0])
    return {"effective": res["effective"], "outputs": res["outputs_preview"]}


PACK = PackManifest(
    pack_id="core_inputs",
    name="Базовые входы и ассеты",
    version="1.1.0",
    description="Промты, нумерованные картинки (<Picture N>), видео-рефы (<Video N>), аудио (<Audio 1>), загрузка видео и бандлов (.regenerate).",
    nodes=(
        NodeSpec(
            type_id="input.prompt",
            version=1,
            pack_id="core_inputs",
            title="Промт",
            category="Входы",
            description="Текст описания сцены (<Picture 1..9>, <Video 1..16>, <Audio 1>).",
            outputs=(PortSpec("text", PORT_PROMPT, "Текст промта"),),
            widgets=(WidgetSpec("text", "multiline", "Текст промта", default="", placeholder="Опишите сцену, камеру и движение..."),),
            resource="cpu",
            color="#92400e",
            compile=_compile_prompt,
            execute=_exec_prompt,
        ),
        NodeSpec(
            type_id="input.references",
            version=1,
            pack_id="core_inputs",
            title="Референсы (картинки)",
            category="Входы",
            description="Упорядоченный список изображений <Picture 1..9> с зумом, кропом и режимом :prompt.",
            outputs=(PortSpec("images", PORT_IMAGES, "Референсы"),),
            widgets=(
                WidgetSpec(
                    "files",
                    "file_list",
                    "Изображения (<Picture 1..9>)",
                    default=[],
                    accept="image/*",
                    media_kind="image",
                    upload_role="ref",
                    max_items=9,
                    allow_crop=True,
                    allow_prompt_only=True,
                    allow_ref_size=True,
                ),
            ),
            resource="cpu",
            color="#075985",
            compile=_compile_refs,
            execute=_exec_refs,
        ),
        NodeSpec(
            type_id="input.videos",
            version=1,
            pack_id="core_inputs",
            title="Видео-референсы",
            category="Входы",
            description="Упорядоченный список видео-референсов <Video 1..16> для Tela 0.5.20 Ref2VA с поддержкой :prompt (только Qwen3-VL без переноса форм).",
            outputs=(PortSpec("videos", PORT_VIDEOS, "Видео-рефы"),),
            widgets=(
                WidgetSpec(
                    "files",
                    "file_list",
                    "Видео (<Video 1..16>)",
                    default=[],
                    accept="video/mp4,video/quicktime,video/x-matroska,video/webm,.mp4,.mov,.mkv,.webm,.avi",
                    media_kind="video",
                    upload_role="video",
                    max_items=16,
                    allow_prompt_only=True,
                ),
            ),
            resource="cpu",
            color="#0f766e",
            compile=_compile_videos,
            execute=_exec_videos,
        ),
        NodeSpec(
            type_id="input.audio",
            version=1,
            pack_id="core_inputs",
            title="Аудио-референс",
            category="Входы",
            description="Голосовой/музыкальный референс <Audio 1> для аудио-липсинка и стиля в Tela 0.5.20.",
            outputs=(PortSpec("audio", PORT_AUDIO, "Аудио (<Audio 1>)"),),
            widgets=(
                WidgetSpec(
                    "file",
                    "file",
                    "Аудиофайл (<Audio 1>)",
                    default="",
                    accept="audio/*,.wav,.mp3,.flac,.ogg,.m4a",
                    media_kind="audio",
                    upload_role="audio",
                ),
            ),
            resource="cpu",
            color="#be185d",
            compile=_compile_audio,
            execute=_exec_audio,
        ),
        NodeSpec(
            type_id="input.image",
            version=1,
            pack_id="core_inputs",
            title="Изображение (Tail / Control)",
            category="Входы",
            description="Одиночное изображение (Tail-кадр, референс для кропа или ControlNet).",
            outputs=(PortSpec("image", PORT_IMAGE, "Изображение"),),
            widgets=(
                WidgetSpec(
                    "file",
                    "file",
                    "Файл изображения",
                    default="",
                    accept="image/*",
                    media_kind="image",
                    upload_role="ref",
                    allow_crop=True,
                ),
            ),
            resource="cpu",
            color="#0369a1",
            compile=_compile_image,
            execute=_exec_image,
        ),
        NodeSpec(
            type_id="input.load_video",
            version=1,
            pack_id="core_inputs",
            title="Загрузить видео (MP4)",
            category="Входы",
            description="Входной видеофайл для апскейла, ControlNet или сравнения.",
            outputs=(PortSpec("video", PORT_VIDEO, "Видео"),),
            widgets=(
                WidgetSpec(
                    "file",
                    "file",
                    "Путь к MP4",
                    default="",
                    accept="video/mp4,.mp4,.mov,.mkv,.webm,.avi",
                    media_kind="video",
                    upload_role="video",
                ),
            ),
            resource="cpu",
            color="#166534",
            compile=_compile_video,
            execute=_exec_video,
        ),
        NodeSpec(
            type_id="input.load_draft_bundle",
            version=1,
            pack_id="core_inputs",
            title="Загрузить черновик (.regenerate)",
            category="Входы",
            description="Подключает сохранённый пакет .regenerate для ветвления без повторного рендера Stage 1.",
            outputs=(
                PortSpec("bundle", PORT_DRAFT_BUNDLE, "DraftBundle"),
                PortSpec("video", PORT_VIDEO, "Превью черновика"),
            ),
            widgets=(
                WidgetSpec(
                    "bundle_path",
                    "file",
                    "Папка .regenerate",
                    default="",
                    accept=".regenerate",
                    upload_role="",
                ),
            ),
            resource="cpu",
            color="#6b21a8",
            compile=_compile_load_bundle,
            execute=_exec_load_bundle,
        ),
    ),
)
