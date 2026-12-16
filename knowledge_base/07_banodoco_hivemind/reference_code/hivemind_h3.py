#!/usr/bin/env python3
"""Read-only Banodoco Hivemind CLI tailored for fast MiniMax-H3 research in Tela 2.0.

Wraps the vendored MIT executors under ``../upstream/executors/`` with:
- Verified MiniMax-H3 + Brain of BNDC channel presets from ``../templates/h3_channels.json``
- Safe multi-channel fan-out with per-channel error isolation and upstream relevance ranking
- Lossless string handling for all Discord snowflake IDs
- Automatic Windows UTF-8 stdout/stderr reconfiguration
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
from pathlib import Path
import re
import sys
from typing import Any
import urllib.error


_SKILL_ROOT = Path(__file__).resolve().parents[1]
_UPSTREAM_ROOT = _SKILL_ROOT / "upstream"
_CHANNELS_JSON = _SKILL_ROOT / "templates" / "h3_channels.json"
_SNOWFLAKE_FIELDS = frozenset(
    {
        "message_id",
        "channel_id",
        "guild_id",
        "author_id",
        "thread_id",
        "reference_id",
        "item_id",
        "revision_id",
        "current_revision_id",
        "linked_id",
        "source_id",
        "id",
    }
)
_MESSAGE_FILTER_COLUMNS = (
    "message_id,channel_id,guild_id,author_id,thread_id,reference_id,"
    "is_pinned,reaction_count,attachments,content,created_at,channel_name"
)
_MESSAGE_FEED_COLUMNS = "message_id,content,author_name,channel_name,created_at,guild_id,channel_id"
_SNIPPET_MAX_CHARS = 320


def _reconfigure_utf8() -> None:
    """Prevent UnicodeEncodeError on Windows cp1251/cp866 consoles."""
    for stream in (sys.stdout, sys.stderr):
        reconf = getattr(stream, "reconfigure", None)
        if callable(reconf):
            try:
                reconf(encoding="utf-8", errors="replace")
            except Exception:
                pass


def _ensure_upstream_imports():
    upstream_str = str(_UPSTREAM_ROOT)
    if upstream_str not in sys.path:
        sys.path.insert(0, upstream_str)
    from executors import _common as common_mod
    from executors.get_item import run as get_item_mod
    from executors.refresh_media import run as refresh_media_mod
    from executors.search import run as search_mod

    return common_mod, search_mod, get_item_mod, refresh_media_mod


def load_channel_config() -> dict[str, Any]:
    """Load verified MiniMax-H3 channel registry and scope presets."""
    return json.loads(_CHANNELS_JSON.read_text(encoding="utf-8"))


def _validate_digits(value: str, label: str) -> str:
    cleaned = str(value).strip()
    if not cleaned or not cleaned.isdigit():
        raise ValueError(f"{label} должен быть положительным целым числом (строкой цифр), получено: {value!r}")
    return cleaned


def _stringify_snowflakes(obj: Any) -> Any:
    """Recursively convert known Discord/resource ID fields to strings."""
    if isinstance(obj, list):
        return [_stringify_snowflakes(v) for v in obj]
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if k in _SNOWFLAKE_FIELDS and v is not None and not isinstance(v, bool):
                out[k] = str(v)
            else:
                out[k] = _stringify_snowflakes(v)
        return out
    return obj


def _clip_snippet(text: str | None, limit: int = _SNIPPET_MAX_CHARS) -> str:
    collapsed = re.sub(r"\s+", " ", (text or "").strip())
    if len(collapsed) <= limit:
        return collapsed
    return collapsed[: max(1, limit - 1)].rstrip() + "…"


def _discord_permalink(guild_id: Any, channel_id: Any, message_id: Any) -> str | None:
    if guild_id is not None and channel_id is not None and message_id is not None:
        return f"https://discord.com/channels/{guild_id}/{channel_id}/{message_id}"
    return None


def _friendly_error_hint(messages: list[str]) -> str | None:
    joined = "\n".join(messages)
    if "57014" in joined or "HTTP Error 500" in joined or "500" in joined:
        return (
            "Подсказка [57014 / HTTP 500]: анонимная роль Supabase ограничена бюджетом ~3 с на запрос; "
            "также несуществующее имя --channel вызывает 500. Попробуйте --scope h3-core, один "
            "проверенный канал из `channels`, или более редкие/точные слова."
        )
    if "URLError" in joined or "urlopen error" in joined or "timed out" in joined.lower():
        return (
            "Подсказка [сеть]: нет исходящего HTTPS-доступа к ujlwuvkrxlvoswwkerdf.supabase.co "
            "(ожидаемо в офлайн-песочнице; передайте точную CLI-команду владельцу или Неону)."
        )
    return None


def _format_http_error(exc: Exception) -> str:
    if isinstance(exc, urllib.error.HTTPError):
        body = ""
        try:
            body = exc.read(300).decode("utf-8", errors="replace").strip()
        except Exception:
            body = ""
        suffix = f": {body}" if body else ""
        return f"HTTP {exc.code} {exc.reason}{suffix}"
    return f"{type(exc).__name__}: {exc}"


def _shape_message_row(row: dict[str, Any]) -> dict[str, Any]:
    msg_id = str(row.get("message_id"))
    ch_id = str(row["channel_id"]) if row.get("channel_id") is not None else None
    g_id = str(row["guild_id"]) if row.get("guild_id") is not None else None
    content = row.get("content") or ""
    attachments_raw = row.get("attachments") if isinstance(row.get("attachments"), list) else []
    att_names = [
        str(att.get("filename"))
        for att in attachments_raw
        if isinstance(att, dict) and att.get("filename")
    ]
    out: dict[str, Any] = {
        "kind": "message",
        "item_id": msg_id,
        "channel_id": ch_id,
        "guild_id": g_id,
        "author": row.get("author_name") or (f"author:{row['author_id']}" if row.get("author_id") else None),
        "author_id": str(row["author_id"]) if row.get("author_id") is not None else None,
        "context": row.get("channel_name"),
        "thread_id": str(row["thread_id"]) if row.get("thread_id") is not None else None,
        "reference_id": str(row["reference_id"]) if row.get("reference_id") is not None else None,
        "is_pinned": row.get("is_pinned"),
        "reaction_count": row.get("reaction_count"),
        "attachments": att_names,
        "url": _discord_permalink(g_id, ch_id, msg_id),
        "created_at": row.get("created_at"),
        "body": content,
    }
    return out


def _query_message_filters(
    *,
    filter_params: dict[str, str],
    order: str,
    limit: int,
) -> list[dict[str, Any]]:
    common_mod, _, _, _ = _ensure_upstream_imports()
    params = {
        "select": _MESSAGE_FILTER_COLUMNS,
        "order": order,
        "limit": str(max(1, limit)),
    }
    params.update(filter_params)
    rows = common_mod.postgrest_get(
        "message_filters",
        params=params,
        endpoint=common_mod.resolve_endpoint(),
        anon_key=common_mod.resolve_anon_key(),
    )
    if not isinstance(rows, list):
        rows = [rows] if isinstance(rows, dict) and rows else []
    return [_shape_message_row(r) for r in rows]


def _run_search(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    common_mod, search_mod, _, _ = _ensure_upstream_imports()
    cfg = load_channel_config()
    endpoint = common_mod.resolve_endpoint()
    anon_key = common_mod.resolve_anon_key()

    query_text = " ".join(args.query).strip()
    user_kinds = [k.strip() for k in args.kinds.split(",") if k.strip()] if args.kinds else None
    user_sources = [s.strip() for s in args.sources.split(",") if s.strip()] if args.sources else None

    if user_kinds is not None and "distillation" in user_kinds:
        return {"error": "distillation search was removed; search resources or messages instead"}, 2

    want_messages = user_kinds is None or "message" in user_kinds
    want_resources = user_kinds is None or any(k != "message" for k in user_kinds)

    tokens = search_mod._distinctive_tokens(query_text, search_mod._SQL_TOKEN_CAP)
    rank_tokens = search_mod._distinctive_tokens(query_text, search_mod._RANK_TOKEN_CAP)
    phrase = search_mod._phrase_tokens(query_text)

    if not tokens:
        return {"error": "query contains no searchable tokens (letters or numbers)"}, 2

    kind_filters: dict[str, list[str]] = {}
    if user_kinds is not None and want_resources:
        kf = search_mod._resource_kind_filter(user_kinds)
        if kf:
            kind_filters["resources"] = kf

    limit = max(1, args.limit)
    offset = max(0, args.offset)
    warnings: list[str] = []
    raw_rows: list[tuple[str, dict[str, Any]]] = []
    channels_queried: list[str] = []

    single_mode = bool(args.channel or args.thread or args.scope == "all")
    if single_mode:
        scopes: list[tuple[str, list[str]]] = []
        if args.thread:
            if not want_messages:
                return {"error": "--thread searches messages; omit --kinds or include message"}, 2
            scopes.append(("message_filters", tokens))
        elif args.channel or args.author:
            if not want_messages:
                return {"error": "--channel/--author search messages; omit --kinds or include message"}, 2
            scopes.append(("message_feed", tokens))
            if args.channel:
                channels_queried = [args.channel]
        else:
            if want_messages:
                scopes.append(("message_feed", tokens))
            if want_resources and not args.no_resources:
                scopes.append(("resources", tokens))
        if not scopes:
            return {"error": "no searchable kinds selected"}, 2

        try:
            raw_rows, warnings = search_mod._run_scopes(
                scopes,
                sources=user_sources,
                since=args.since,
                until=args.until,
                limit=search_mod._POOL_LIMIT,
                endpoint=endpoint,
                anon_key=anon_key,
                kind_filters=kind_filters,
                channel=args.channel,
                author=args.author,
                thread=args.thread,
            )
        except Exception as exc:
            warnings.append(f"search: {_format_http_error(exc)}")
    else:
        channels = list(cfg.get("scopes", {}).get(args.scope, []))
        channels_queried = channels
        tasks: list[tuple[str, list[tuple[str, list[str]]], str | None]] = []
        if want_messages:
            for ch in channels:
                tasks.append((f"channel:{ch}", [("message_feed", tokens)], ch))
        if want_resources and not args.no_resources and not args.author:
            tasks.append(("resources", [("resources", tokens)], None))
        if not tasks:
            return {"error": "no searchable kinds/channels selected"}, 2

        def _fetch_one(
            label: str, scopes_arg: list[tuple[str, list[str]]], ch_name: str | None
        ) -> tuple[str, list[tuple[str, dict[str, Any]]], list[str]]:
            rows, errs = search_mod._run_scopes(
                scopes_arg,
                sources=user_sources,
                since=args.since,
                until=args.until,
                limit=search_mod._POOL_LIMIT,
                endpoint=endpoint,
                anon_key=anon_key,
                kind_filters=kind_filters,
                channel=ch_name,
                author=args.author if ch_name else None,
            )
            tagged = [f"[{label}] {e}" for e in errs]
            return label, rows, tagged

        with ThreadPoolExecutor(max_workers=3) as pool:
            futs = [pool.submit(_fetch_one, lbl, sc, ch) for lbl, sc, ch in tasks]
            for fut in as_completed(futs):
                try:
                    _, batch, errs = fut.result()
                    raw_rows.extend(batch)
                    warnings.extend(errs)
                except Exception as exc:
                    warnings.append(_format_http_error(exc))

    if not raw_rows and warnings:
        hint = _friendly_error_hint(warnings)
        err_payload: dict[str, Any] = {"error": "; ".join(warnings)}
        if hint:
            err_payload["hint"] = hint
        return err_payload, 2

    effective_offset = offset if single_mode else 0
    if offset and not single_mode:
        warnings.append("--offset поддерживается только с --channel или --scope all; для multi-channel смещение сброшено в 0.")

    merged = search_mod._merge_results(
        raw_rows,
        rank_tokens,
        phrase,
        limit,
        offset=effective_offset,
        sort=args.sort,
    )
    total = int(merged.get("total") or 0)
    merged["page"] = (effective_offset // limit + 1) if total else 0
    merged["pages"] = ((total + limit - 1) // limit) if total else 0
    merged["next_offset"] = (effective_offset + limit) if merged.get("has_more") else None
    merged["query"] = query_text
    merged["scope"] = args.channel or ("thread:" + args.thread if args.thread else args.scope)
    merged["channels_queried"] = channels_queried
    if warnings:
        merged["warnings"] = warnings
    return _stringify_snowflakes(merged), 0


def _emit_result(payload: dict[str, Any], args: argparse.Namespace, kind_label: str) -> None:
    common_mod, _, _, _ = _ensure_upstream_imports()
    out_path = getattr(args, "out", None)
    as_json = bool(getattr(args, "json", False))
    safe_payload = _stringify_snowflakes(payload)

    if out_path:
        common_mod.output_json(safe_payload, out_path)
        count = len(safe_payload.get("results", [])) if "results" in safe_payload else (1 if "item" in safe_payload else 0)
        sys.stderr.write(f"[hivemind_h3] {kind_label}: записано в {out_path} (items={count})\n")
        return

    if as_json or "error" in safe_payload:
        common_mod.output_json(safe_payload, None)
        return

    _print_human_readable(safe_payload, kind_label)


def _print_human_readable(payload: dict[str, Any], kind_label: str) -> None:
    if kind_label == "channels":
        print(f"База Hivemind ({payload.get('endpoint_default', '')}) · проверено {payload.get('verified_at', '')}")
        print("\nКаналы:")
        for ch in payload.get("channels", []):
            print(f"  - {ch['name']} (id={ch['id']}, {ch['group']}): {ch['role']}")
        print("\nПресеты --scope:")
        for scope, names in payload.get("scopes", {}).items():
            target = ", ".join(names) if names else "(весь публичный корпус Hivemind)"
            print(f"  - {scope}: {target}")
        extras = payload.get("extra_topics", [])
        if extras:
            print(f"\nДоп. общие каналы (выбирать через --channel): {', '.join(extras)}")
        return

    if kind_label == "item":
        item = payload.get("item", {})
        print(
            f"[ITEM] kind={item.get('kind', payload.get('kind'))} "
            f"id={item.get('item_id') or item.get('message_id') or item.get('id')} "
            f"channel={item.get('channel_name') or item.get('source') or '-'} "
            f"date={(item.get('created_at') or '')[:10]} author={item.get('author_name') or item.get('author') or '-'}"
        )
        if item.get("title"):
            print(f"Title: {item['title']}")
        body = item.get("body") or item.get("content") or ""
        print(body)
        for key in ("references", "cited_by"):
            refs = payload.get(key)
            if refs:
                print(f"\n{key}: {len(refs)} шт.")
        return

    if kind_label == "refresh-media":
        print(json.dumps(payload, indent=2, ensure_ascii=False))
        return

    rows = payload.get("results", [])
    header_parts = [f"[hivemind_h3:{kind_label}] показаны {len(rows)}"]
    if "total" in payload:
        header_parts.append(f"из пула {payload['total']}")
    if payload.get("scope"):
        header_parts.append(f"scope={payload['scope']}")
    print(" | ".join(header_parts))
    if not rows:
        print("Совпадений не найдено.")
    for idx, hit in enumerate(rows, 1):
        date_s = str(hit.get("created_at") or "")[:10] or "----"
        ctx = hit.get("context") or hit.get("source") or hit.get("kind") or "-"
        author = hit.get("author") or "-"
        item_id = hit.get("item_id") or "-"
        pin_tag = " [PIN]" if hit.get("is_pinned") else ""
        react_tag = f" ♥{hit['reaction_count']}" if hit.get("reaction_count") else ""
        title_s = f" {hit['title']} —" if hit.get("title") else ""
        url_s = f" {hit['url']}" if hit.get("url") else ""
        print(f"{idx}. [{ctx}] {date_s} @{author} (id={item_id}){pin_tag}{react_tag}{url_s}")
        att = hit.get("attachments") or []
        att_s = f" [файлы: {', '.join(att)}]" if att else ""
        print(f"   {title_s} {_clip_snippet(hit.get('body'))}{att_s}".strip())

    warnings = payload.get("warnings") or []
    if warnings:
        print("\nПредупреждения:")
        for w in warnings:
            print(f"  - {w}")
        hint = _friendly_error_hint(warnings)
        if hint:
            print(f"  {hint}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="hivemind_h3",
        description="Read-only Banodoco Hivemind lookup tool tailored for MiniMax-H3.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_ch = sub.add_parser("channels", help="Показать проверенные каналы MiniMax-H3 и пресеты --scope.")
    p_ch.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_ch.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_s = sub.add_parser("search", help="Поиск по Hivemind (по умолчанию --scope h3).")
    p_s.add_argument("query", nargs="+", help="Поисковый запрос.")
    p_s.add_argument(
        "--scope",
        choices=("h3", "h3-core", "summaries", "h3-plus", "all"),
        default="h3",
        help="Набор каналов (по умолчанию: h3).",
    )
    p_s.add_argument("--channel", help="Конкретный канал Discord (перекрывает --scope).")
    p_s.add_argument("--author", help="Фильтр по отображаемому имени автора (только сообщения).")
    p_s.add_argument("--kinds", help="Фильтр типов через запятую (message,resource,workflow,article,...).")
    p_s.add_argument("--sources", help="Фильтр источников через запятую (banodoco-discord,web,youtube,...).")
    p_s.add_argument("--since", help="Нижняя граница даты ISO-8601 (напр. 2026-12-01).")
    p_s.add_argument("--until", help="Верхняя граница даты ISO-8601.")
    p_s.add_argument("--thread", help="ID треда Discord (snowflake, только цифры).")
    p_s.add_argument("--limit", type=int, default=15, help="Макс. результатов (по умолчанию: 15).")
    p_s.add_argument("--offset", type=int, default=0, help="Смещение (для --channel или --scope all).")
    p_s.add_argument("--sort", choices=("relevance", "recent"), default="relevance", help="Сортировка.")
    p_s.add_argument("--no-resources", action="store_true", help="Пропустить глобальную таблицу resources.")
    p_s.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_s.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_rec = sub.add_parser("recent", help="Последние сообщения выбранного канала.")
    p_rec.add_argument("--channel", default="minimax_h3_resources", help="Имя канала (по умолчанию minimax_h3_resources).")
    p_rec.add_argument("--limit", type=int, default=15, help="Сколько сообщений загрузить.")
    p_rec.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_rec.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_item = sub.add_parser("item", help="Получить полный текст сообщения, ресурса или ревизии по ID.")
    p_item.add_argument("kind", choices=("message", "resource", "revision"), help="Тип объекта.")
    p_item.add_argument("id", help="Числовой ID (snowflake для message).")
    p_item.add_argument("--revision-id", help="Точная ревизия для resource.")
    p_item.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_item.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_thr = sub.add_parser("thread", help="Прочитать сообщения ветки (thread_id) по возрастанию времени.")
    p_thr.add_argument("thread_id", help="Discord thread_id (строка цифр).")
    p_thr.add_argument("--limit", type=int, default=50, help="Макс. сообщений.")
    p_thr.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_thr.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_rep = sub.add_parser("replies", help="Показать прямые ответы на сообщение (reference_id).")
    p_rep.add_argument("message_id", help="Discord message_id (строка цифр).")
    p_rep.add_argument("--limit", type=int, default=30, help="Макс. ответов.")
    p_rep.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_rep.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_pin = sub.add_parser("pinned", help="Закреплённые сообщения (is_pinned=true).")
    p_pin.add_argument("--channel", help="Необязательный фильтр по channel_name.")
    p_pin.add_argument("--limit", type=int, default=25, help="Макс. записей.")
    p_pin.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_pin.add_argument("--out", help="Сохранить JSON в указанный файл.")

    p_ref = sub.add_parser("refresh-media", help="Обновить протухшие ссылки вложений Discord CDN.")
    p_ref.add_argument("message_id", help="Discord message_id (строка цифр).")
    p_ref.add_argument("--json", action="store_true", help="Вывести JSON в stdout.")
    p_ref.add_argument("--out", help="Сохранить JSON в указанный файл.")

    return parser


def main(argv: list[str] | None = None) -> int:
    _reconfigure_utf8()
    args = build_parser().parse_args(argv)
    common_mod, _, get_item_mod, refresh_media_mod = _ensure_upstream_imports()

    try:
        if args.command == "channels":
            payload = load_channel_config()
            _emit_result(payload, args, "channels")
            return 0

        if args.command == "search":
            if args.thread:
                _validate_digits(args.thread, "thread_id")
            payload, rc = _run_search(args)
            _emit_result(payload, args, "search")
            return rc

        if args.command == "recent":
            rows = common_mod.postgrest_get(
                "message_feed",
                params={
                    "select": _MESSAGE_FEED_COLUMNS,
                    "channel_name": f"eq.{args.channel}",
                    "order": "created_at.desc",
                    "limit": str(max(1, args.limit)),
                },
                endpoint=common_mod.resolve_endpoint(),
                anon_key=common_mod.resolve_anon_key(),
            )
            if not isinstance(rows, list):
                rows = [rows] if isinstance(rows, dict) and rows else []
            payload = {
                "scope": args.channel,
                "results": [_shape_message_row(r) for r in rows],
            }
            _emit_result(payload, args, "recent")
            return 0

        if args.command == "item":
            ident = _validate_digits(args.id, "id")
            rev_id = _validate_digits(args.revision_id, "revision_id") if args.revision_id else None
            payload = get_item_mod._assemble_result(
                args.kind,
                ident,
                endpoint=common_mod.resolve_endpoint(),
                anon_key=common_mod.resolve_anon_key(),
                revision_id=rev_id,
            )
            rc = 2 if "error" in payload else 0
            if rc == 0:
                payload["kind"] = args.kind
            _emit_result(payload, args, "item")
            return rc

        if args.command == "thread":
            tid = _validate_digits(args.thread_id, "thread_id")
            rows = _query_message_filters(
                filter_params={"thread_id": f"eq.{tid}"},
                order="created_at.asc",
                limit=args.limit,
            )
            _emit_result({"scope": f"thread:{tid}", "results": rows}, args, "thread")
            return 0

        if args.command == "replies":
            mid = _validate_digits(args.message_id, "message_id")
            rows = _query_message_filters(
                filter_params={"reference_id": f"eq.{mid}"},
                order="created_at.asc",
                limit=args.limit,
            )
            _emit_result({"scope": f"replies:{mid}", "results": rows}, args, "replies")
            return 0

        if args.command == "pinned":
            fparams = {"is_pinned": "eq.true"}
            if args.channel:
                fparams["channel_name"] = f"eq.{args.channel}"
            rows = _query_message_filters(
                filter_params=fparams,
                order="created_at.desc",
                limit=args.limit,
            )
            _emit_result({"scope": args.channel or "pinned", "results": rows}, args, "pinned")
            return 0

        if args.command == "refresh-media":
            mid = _validate_digits(args.message_id, "message_id")
            payload = refresh_media_mod.refresh_media(
                mid,
                refresh_url=common_mod.resolve_refresh_media_url(),
                anon_key=common_mod.resolve_anon_key(),
            )
            _emit_result(payload, args, "refresh-media")
            return 0

    except ValueError as exc:
        _emit_result({"error": "validation_error", "detail": str(exc)}, args, args.command)
        return 2
    except (urllib.error.HTTPError, urllib.error.URLError) as exc:
        msg = _format_http_error(exc)
        hint = _friendly_error_hint([msg])
        err: dict[str, Any] = {"error": msg}
        if hint:
            err["hint"] = hint
        _emit_result(err, args, args.command)
        return 2

    return 2


if __name__ == "__main__":
    raise SystemExit(main())
