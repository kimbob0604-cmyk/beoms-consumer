#!/usr/bin/env python3
"""자동 수집기 출력 검증기와 화면용 JSON 변환기.

수동 입력 양식이 아니다. 국내 몰, 아마존, 틱톡 자동 수집기가
공통 스키마로 출력한 CSV 또는 JSON envelope를 받아 검증하고,
통과한 경우에만 화면용 JSON을 원자적으로 교체한다.
검증 실패 시 이전 성공 파일은 그대로 두고 상태 JSON에
오래됨 배너, 실패 사유, 알림 지시를 남긴다.

제품 데이터는 이 코드에 하드코딩하지 않는다. 채널 정의와
스케줄 설정만 코드와 schedule.json에 둔다.

표준 라이브러리만 사용한다.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

KST = timezone(timedelta(hours=9), name="Asia/Seoul")
SCHEMA_VERSION = 1

# 수집기가 출력해야 하는 공통 행 필드. 앞 19개가 공통 필드이고
# 뒤 3개는 수집기 메타데이터 확장 필드다.
FIELDS = [
    "channel", "market", "category", "rank", "product_name", "brand",
    "price", "currency", "rating", "review_count",
    "trend_metric", "trend_value", "trend_period",
    "source_name", "source_url", "collected_at", "last_success_at",
    "status", "note",
    "collector_id", "attempt_at", "next_scheduled_at",
]

REQUIRED_FIELDS = [
    "channel", "market", "category", "product_name",
    "source_name", "source_url", "collected_at", "last_success_at",
    "status",
]

# channel은 구체적인 게시 채널이다. 몰이 다르면 channel이 달라야
# 같은 channel과 category 안 순위 중복 검사가 몰을 넘나들며
# 잘못 충돌하지 않는다.
CHANNELS = {
    "oliveyoung_global": {"group": "domestic_mall", "label": "올리브영 글로벌 주문", "kind": "sales", "collector_id": "domestic_mall_collector"},
    "oliveyoung": {"group": "domestic_mall", "label": "올리브영 한국 인기", "kind": "sales", "collector_id": "domestic_mall_collector"},
    "hwahae": {"group": "domestic_mall", "label": "화해", "kind": "sales", "collector_id": "domestic_mall_collector"},
    "musinsa": {"group": "domestic_mall", "label": "무신사", "kind": "sales", "collector_id": "domestic_mall_collector"},
    "kakao_gift": {"group": "domestic_mall", "label": "카카오선물하기", "kind": "sales", "collector_id": "domestic_mall_collector"},
    "amazon_us": {"group": "amazon", "label": "아마존 미국", "kind": "sales", "collector_id": "amazon_collector"},
    "amazon_kr": {"group": "amazon", "label": "아마존 한국", "kind": "sales", "collector_id": "amazon_collector"},
    "tiktok_shop_us": {"group": "tiktok_shop", "label": "틱톡샵 미국", "kind": "sales", "collector_id": "tiktok_shop_collector"},
    "tiktok_kr": {"group": "tiktok_content", "label": "틱톡 한국", "kind": "trend", "collector_id": "tiktok_collector"},
    "tiktok_us": {"group": "tiktok_content", "label": "틱톡 미국", "kind": "trend", "collector_id": "tiktok_collector"},
}

# 세 그룹은 화면에서 섹션과 배지를 분리한다. 틱톡 콘텐츠 트렌드를
# 판매 순위처럼 표시하면 안 된다.
GROUPS = [
    {
        "id": "domestic_mall",
        "title": "몰별 판매 순위",
        "badge": "판매 순위",
        "description": "국내 몰과 올리브영 글로벌의 몰별 판매 순위다. 올리브영은 글로벌몰 주문 순위(Top Orders)와 국내 판매 순위(Top in Korea)를 따로 싣는다. 몰마다 산정 방식이 달라 몰을 합쳐 하나의 순위로 만들지 않는다.",
    },
    {
        "id": "amazon",
        "title": "아마존 판매 순위",
        "badge": "판매 순위",
        "description": "아마존 마켓별 판매 순위다. 국내 몰 순위와 합치지 않는다.",
    },
    {
        "id": "tiktok_shop",
        "title": "틱톡샵 판매 순위",
        "badge": "판매 추정 순위",
        "description": "틱톡샵 미국 뷰티의 최근 30일 판매수량 순위다. 제3자가 공개 판매 수를 세어 추정한 값이며 틱톡 공식 순위가 아니다. 콘텐츠 트렌드와 합치지 않는다.",
    },
    {
        "id": "tiktok_content",
        "title": "틱톡 콘텐츠 트렌드",
        "badge": "콘텐츠 트렌드, 판매 순위 아님",
        "description": "틱톡 콘텐츠 지표다. 판매량이나 판매 순위가 아니므로 순위 배지를 붙이지 않는다.",
    },
]

ALLOWED_STATUS = {"ok", "stale", "failed", "sample"}
ALLOWED_CURRENCIES = {"KRW", "USD", "JPY", "EUR", "CNY", "GBP"}
ALLOWED_TREND_METRICS = {
    "views", "likes", "comments", "shares", "saves",
    "search_volume", "hashtag_views", "mention_count",
}
TREND_PERIOD_RE = re.compile(r"^(\d+d|\d{4}-\d{2}-\d{2}/\d{4}-\d{2}-\d{2})$")
DEFAULT_WARN_HOURS = 24
DEFAULT_STALE_HOURS = 72


@dataclass
class Issue:
    code: str
    severity: str  # error 또는 warning
    message: str
    row: int | None = None
    field: str | None = None
    channel: str | None = None

    def to_dict(self) -> dict:
        return {
            "code": self.code,
            "severity": self.severity,
            "row": self.row,
            "field": self.field,
            "channel": self.channel,
            "message": self.message,
        }


@dataclass
class LoadedInput:
    rows: list[dict]
    run: dict = field(default_factory=dict)
    source_format: str = "csv"
    session_run: dict = field(default_factory=dict)       # 맥북 세션 수집기 실행 메타데이터
    merge_info: dict = field(default_factory=dict)        # 병합 요약(채널별 행 수 확인용)
    preserved_channels: list = field(default_factory=list)  # 이전 값을 오래됨 표시로 유지한 채널


def parse_datetime(value) -> datetime | None:
    """ISO 날짜 또는 날짜시각을 KST 기준 aware datetime으로 읽는다."""
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    try:
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
            return datetime.fromisoformat(text).replace(tzinfo=KST)
        parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=KST)
        return parsed
    except ValueError:
        return None


def iso(dt: datetime | None) -> str | None:
    return dt.astimezone(KST).isoformat() if dt else None


def clean(value) -> str:
    if value is None:
        return ""
    return str(value).strip()


def load_schedule(path: Path | None) -> dict:
    if path is None:
        path = Path(__file__).with_name("schedule.json")
    if not path.exists():
        return {"timezone": "Asia/Seoul", "channels": {}, "alert": {}}
    return json.loads(path.read_text(encoding="utf-8"))


def channel_schedule(schedule: dict, channel: str) -> dict:
    return (schedule.get("channels") or {}).get(channel) or {}


def next_scheduled_at(schedule: dict, channel: str, reference: datetime) -> datetime | None:
    """schedule.json의 run_times_kst로 다음 수집 예정 시각을 계산한다."""
    cfg = channel_schedule(schedule, channel)
    run_times = cfg.get("run_times_kst") or []
    ref_kst = reference.astimezone(KST)
    candidates = []
    for day_offset in (0, 1):
        day = (ref_kst + timedelta(days=day_offset)).date()
        for text in run_times:
            try:
                hour, minute = (int(part) for part in str(text).split(":"))
            except (ValueError, TypeError):
                continue
            candidate = datetime.combine(day, time(hour, minute), tzinfo=KST)
            if candidate > ref_kst:
                candidates.append(candidate)
    if candidates:
        return min(candidates)
    interval = cfg.get("interval_hours")
    if interval:
        return ref_kst + timedelta(hours=float(interval))
    return None


def load_input(path: Path, run_meta_path: Path | None = None) -> LoadedInput:
    """CSV 행 목록, JSON 행 목록, JSON envelope를 모두 읽는다."""
    suffix = path.suffix.lower()
    if suffix == ".csv":
        with path.open(newline="", encoding="utf-8-sig") as handle:
            reader = csv.DictReader(handle)
            rows = [{k: (v if v is not None else "") for k, v in row.items() if k}
                    for row in reader]
        run = {}
        if run_meta_path:
            run = json.loads(run_meta_path.read_text(encoding="utf-8"))
            if isinstance(run, dict) and isinstance(run.get("run"), dict):
                run = run["run"]
        return LoadedInput(rows=rows, run=run or {}, source_format="csv")
    if suffix == ".json":
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, list):
            return LoadedInput(rows=data, run={}, source_format="json_list")
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            run = data.get("run") if isinstance(data.get("run"), dict) else {}
            return LoadedInput(rows=data["rows"], run=run, source_format="json_envelope")
        raise ValueError("JSON 입력은 행 목록이거나 rows를 가진 envelope여야 한다")
    raise ValueError(f"지원하지 않는 입력 형식이다: {path.suffix}")


def mac_session_channels(schedule: dict) -> list[str]:
    """맥북 Chrome 세션에 의존하는 채널. ranking_schedule.json 에서 enabled 이고 dependency 가 mac_browser_session 인 것."""
    out = []
    for name in CHANNELS:
        cfg = channel_schedule(schedule, name)
        if cfg.get("enabled") and cfg.get("dependency") == "mac_browser_session":
            out.append(name)
    return out


def previous_channel_rows(path: Path | None, channel: str) -> list[dict]:
    """이전 성공 출력(화면용 JSON)에서 한 채널의 행을 읽는다. 없거나 깨졌으면 빈 목록."""
    if path is None or not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rows: list[dict] = []
    if isinstance(data, dict):
        for section in data.get("sections") or []:
            for item in (section.get("channels") or []):
                if item.get("channel") == channel:
                    rows.extend(r for r in (item.get("items") or []) if isinstance(r, dict))
    return rows


def row_key(row: dict) -> tuple:
    """맥북 세션 행이 무료 수집 행을 덮는 기준: 같은 channel, category, rank. rank 가 없는 행은 제품명으로 구분한다.
    무료 수집이 같은 채널을 더 늦게 받았으면 그 채널의 맥북 세션 행은 쓰지 않는다(merge_inputs)."""
    rank = clean(row.get("rank"))
    return (clean(row.get("channel")), clean(row.get("category")),
            rank if rank else "name:" + clean(row.get("product_name")))


# 화장품 순위 화면에 올리지 않는 틱톡 해시태그(구강 주제). 수집기 메모에 "구강 주제 포함 가능"으로 표시된 값이다.
# 판매 순위가 아닌 트렌드 행(rank 없음)에만 적용하고, 제외한 개수는 병합 정보에 남긴다.
OFF_TOPIC_TREND_TERMS = ("toothache", "yellowteethcheck")


def drop_off_topic_trends(rows: list[dict]) -> tuple[list[dict], list[str]]:
    kept, dropped = [], []
    for row in rows:
        name = clean(row.get("product_name")).lower()
        if not clean(row.get("rank")) and any(term in name for term in OFF_TOPIC_TREND_TERMS):
            dropped.append(clean(row.get("product_name")))
        else:
            kept.append(row)
    return kept, dropped


def merge_inputs(base: LoadedInput, session_path: Path, schedule: dict,
                 previous_path: Path | None) -> tuple[LoadedInput, list[Issue]]:
    """무료 수집 행과 맥북 세션 행을 합친다.

    - 같은 channel, category, rank 가 겹치면 맥북 세션 행이 이긴다. 다른 행은 그대로 남는다.
    - 무료 수집이 같은 채널을 맥북 세션보다 늦게 받았으면 그 채널의 맥북 세션 행은 버린다.
      (2026-12-29: 카카오선물하기를 공개 주소로 매일 받게 되면서, 12-17 에 화면으로 읽어 둔 옛 행이 새 행을 덮지 않게 했다.)
    - 맥북 세션 의존 채널의 행이 합친 결과에 하나도 없으면 조용히 비우지 않는다.
      이전 성공 출력에 그 채널 행이 있으면 오래됨 표시로 유지하고(경고), 없으면 오류로 변환을 실패시킨다.
    """
    issues: list[Issue] = []
    session_rows: list[dict] = []
    session_run: dict = {}
    if session_path.exists():
        try:
            session = load_input(session_path)
            session_rows = [r for r in session.rows if isinstance(r, dict)]
            session_run = session.run
        except (OSError, ValueError) as exc:
            issues.append(Issue("mac_session_unreadable", "warning",
                                f"맥북 세션 수집 파일을 읽지 못했다: {exc}"))
    else:
        issues.append(Issue("mac_session_missing", "warning",
                            f"맥북 세션 수집 파일이 없다: {session_path}"))
    if session_path.exists() and not session_rows and not issues:
        issues.append(Issue("mac_session_empty", "warning",
                            f"맥북 세션 수집 파일에 행이 없다: {session_path}"))

    merged: list[dict] = []
    index: dict[tuple, int] = {}
    for row in base.rows:
        index[row_key(row)] = len(merged)
        merged.append(row)
    overridden = 0
    free_latest: dict[str, datetime] = {}
    for row in base.rows:
        when = parse_datetime(clean(row.get("collected_at")))
        channel = clean(row.get("channel"))
        if when and (channel not in free_latest or when > free_latest[channel]):
            free_latest[channel] = when
    skipped_older: dict[str, int] = {}
    for row in session_rows:
        channel = clean(row.get("channel"))
        when = parse_datetime(clean(row.get("collected_at")))
        if channel in free_latest and (when is None or when < free_latest[channel]):
            skipped_older[channel] = skipped_older.get(channel, 0) + 1
            continue
        key = row_key(row)
        if key in index:
            merged[index[key]] = row
            overridden += 1
        else:
            index[key] = len(merged)
            merged.append(row)

    present = {clean(r.get("channel")) for r in merged}
    preserved: list[str] = []
    missing: list[str] = []
    for channel in mac_session_channels(schedule):
        if channel in present:
            continue
        old_rows = previous_channel_rows(previous_path, channel)
        label = CHANNELS[channel]["label"]
        if old_rows:
            merged.extend(old_rows)
            preserved.append(channel)
            issues.append(Issue("mac_session_channel_preserved", "warning",
                                f"{label} 행이 이번 맥북 세션 수집에 없어 이전 성공 행 {len(old_rows)}개를 오래됨 표시로 유지한다.",
                                channel=channel))
        else:
            missing.append(channel)
            issues.append(Issue("mac_session_channel_missing", "error",
                                f"{label} 행이 이번 맥북 세션 수집에도 이전 성공 출력에도 없다. "
                                "행이 조용히 사라진 순위 파일을 만들지 않고 변환을 실패시킨다.",
                                channel=channel))
    # 공개 주소로 받는 채널도 하루 못 받았다고 화면에서 사라지면 안 된다: 이전 성공 행이 있으면 오래됨 표시로 유지한다.
    # (이전 행도 없으면 그냥 비워 둔다. 새로 넣은 채널이 첫날 실패했다고 다른 채널까지 막지 않는다.)
    for channel in CHANNELS:
        if channel in present or channel in preserved or channel in missing:
            continue
        if not channel_schedule(schedule, channel).get("enabled"):
            continue
        old_rows = previous_channel_rows(previous_path, channel)
        if old_rows:
            merged.extend(old_rows)
            preserved.append(channel)
            issues.append(Issue("channel_preserved", "warning",
                                f"{CHANNELS[channel]['label']} 행을 이번에 받지 못해 이전 성공 행 {len(old_rows)}개를 오래됨 표시로 유지한다.",
                                channel=channel))
    merged_total = len(merged)
    merged, off_topic = drop_off_topic_trends(merged)
    info = {
        "enabled": True,
        "session_input": str(session_path),
        "free_rows": len(base.rows),
        "session_rows": len(session_rows),
        "overridden_by_session": overridden,
        "session_skipped_older": skipped_older,
        "preserved_channels": preserved,
        "missing_channels": missing,
        "total_rows": merged_total,
        "excluded_off_topic": off_topic,
        "published_rows": len(merged),
    }
    return LoadedInput(rows=merged, run=base.run, source_format=base.source_format,
                       session_run=session_run, merge_info=info,
                       preserved_channels=preserved), issues


def channel_row_counts(rows: list[dict]) -> dict:
    """게시 행(견본 제외)의 채널별 행 수."""
    counts: dict[str, int] = {}
    for row in rows:
        if row["status"] != "sample":
            counts[row["channel"]] = counts.get(row["channel"], 0) + 1
    return counts


def _number(value):
    text = clean(value).replace(",", "")
    if not text:
        return None, None
    try:
        number = float(text)
    except ValueError:
        return None, "숫자로 읽을 수 없다"
    if number == int(number):
        return int(number), None
    return number, None


def validate_rows(rows: list[dict], reference: datetime, schedule: dict,
                  fail_on_stale: bool = False) -> list[Issue]:
    issues: list[Issue] = []

    def err(code, message, row=None, field_name=None, channel=None):
        issues.append(Issue(code, "error", message, row, field_name, channel))

    def warn(code, message, row=None, field_name=None, channel=None):
        severity = "error" if (fail_on_stale and code == "stale_data") else "warning"
        issues.append(Issue(code, severity, message, row, field_name, channel))

    if not rows:
        err("empty_input", "수집기 출력 행이 비어 있다. 빈 결과로 이전 성공 값을 덮지 않는다.")
        return issues

    seen_ranks: dict[tuple, int] = {}

    for index, raw in enumerate(rows, start=1):
        row = {name: clean(raw.get(name)) for name in FIELDS}
        channel = row["channel"] or None
        meta = CHANNELS.get(row["channel"])

        for name in REQUIRED_FIELDS:
            if not row[name]:
                code = "missing_source_url" if name == "source_url" else "missing_required"
                if name == "product_name":
                    code = "empty_product_name"
                err(code, f"필수 필드가 비어 있다: {name}", index, name, channel)

        if row["channel"] and meta is None:
            err("unknown_channel",
                f"허용되지 않은 channel이다: {row['channel']}. 새 채널은 CHANNELS와 schedule.json에 먼저 등록한다.",
                index, "channel", channel)
        if row["status"] and row["status"] not in ALLOWED_STATUS:
            err("unknown_status", f"허용되지 않은 status다: {row['status']}",
                index, "status", channel)
        if row["status"] == "sample" and "견본" not in row["note"] and "fixture" not in row["note"]:
            err("sample_note_missing",
                "status가 sample인 행은 note에 견본 또는 fixture임을 적어야 한다.",
                index, "note", channel)
        if row["status"] == "failed":
            err("row_failed", "status가 failed인 행은 게시할 수 없다. 이전 성공 값을 유지한다.",
                index, "status", channel)

        # 날짜 형식과 오래됨
        parsed_dates = {}
        for name in ("collected_at", "last_success_at", "attempt_at", "next_scheduled_at"):
            if row[name]:
                parsed = parse_datetime(row[name])
                if parsed is None:
                    err("invalid_date", f"날짜 형식이 ISO 날짜나 날짜시각이 아니다: {name}={row[name]}",
                        index, name, channel)
                else:
                    parsed_dates[name] = parsed
        for name in ("collected_at", "last_success_at"):
            parsed = parsed_dates.get(name)
            if parsed and parsed > reference + timedelta(days=1):
                err("future_date", f"{name}이 기준 시각보다 미래다: {row[name]}",
                    index, name, channel)
        last_success = parsed_dates.get("last_success_at")
        collected = parsed_dates.get("collected_at")
        if last_success and collected and last_success > collected + timedelta(days=1):
            warn("last_success_after_collected",
                 "last_success_at이 collected_at보다 뒤다. 수집기 시각 기록을 확인한다.",
                 index, "last_success_at", channel)
        if last_success and row["status"] != "sample":
            cfg = channel_schedule(schedule, row["channel"])
            warn_hours = float(cfg.get("warn_after_hours", DEFAULT_WARN_HOURS))
            stale_hours = float(cfg.get("stale_after_hours", DEFAULT_STALE_HOURS))
            age_hours = (reference - last_success).total_seconds() / 3600
            if age_hours > stale_hours:
                warn("stale_data",
                     f"마지막 성공이 {age_hours:.1f}시간 전이라 오래됨 기준 {stale_hours:.0f}시간을 넘었다. "
                     "최신 값으로 표시하면 안 된다.",
                     index, "last_success_at", channel)
            elif age_hours > warn_hours:
                warn("aging_data",
                     f"마지막 성공이 {age_hours:.1f}시간 전이라 주의 기준 {warn_hours:.0f}시간을 넘었다.",
                     index, "last_success_at", channel)

        # 출처 URL
        if row["source_url"]:
            parsed_url = urlparse(row["source_url"])
            if parsed_url.scheme not in ("http", "https") or not parsed_url.netloc:
                err("invalid_source_url", f"출처 URL 형식이 올바르지 않다: {row['source_url']}",
                    index, "source_url", channel)

        # 숫자 필드
        rank_value, rank_error = _number(row["rank"])
        if row["rank"] and (rank_error or not isinstance(rank_value, int) or rank_value < 1):
            err("invalid_rank", f"rank는 1 이상의 정수여야 한다: {row['rank']}",
                index, "rank", channel)
            rank_value = None
        price_value, price_error = _number(row["price"])
        if row["price"] and price_error:
            err("invalid_number", f"price를 숫자로 읽을 수 없다: {row['price']}",
                index, "price", channel)
        if isinstance(price_value, (int, float)) and price_value < 0:
            err("negative_price", f"price가 음수다: {row['price']}", index, "price", channel)
        if row["price"] and not row["currency"]:
            err("missing_currency", "price가 있으면 currency가 필요하다.", index, "currency", channel)
        if row["currency"] and row["currency"] not in ALLOWED_CURRENCIES:
            err("unknown_currency", f"허용되지 않은 currency다: {row['currency']}",
                index, "currency", channel)
        if row["currency"] and not row["price"]:
            warn("currency_without_price", "price 없이 currency만 있다. 수집기 출력을 확인한다.",
                 index, "currency", channel)
        rating_value, rating_error = _number(row["rating"])
        if row["rating"] and (rating_error or not (0 <= rating_value <= 5)):
            err("rating_out_of_range", f"rating은 0부터 5 사이여야 한다: {row['rating']}",
                index, "rating", channel)
        review_value, review_error = _number(row["review_count"])
        if row["review_count"] and (review_error or not isinstance(review_value, int)
                                     or review_value < 0):
            err("negative_review_count",
                f"review_count는 0 이상의 정수여야 한다: {row['review_count']}",
                index, "review_count", channel)
        trend_value, trend_error = _number(row["trend_value"])
        if row["trend_value"] and trend_error:
            err("invalid_number", f"trend_value를 숫자로 읽을 수 없다: {row['trend_value']}",
                index, "trend_value", channel)
        if isinstance(trend_value, (int, float)) and trend_value < 0:
            err("negative_trend_value", f"trend_value가 음수다: {row['trend_value']}",
                index, "trend_value", channel)

        # 채널별 허용 지표
        if meta is not None:
            if meta["kind"] == "sales":
                if not row["rank"]:
                    err("missing_rank", "판매 순위 채널은 rank가 필수다.", index, "rank", channel)
                for name in ("trend_metric", "trend_value", "trend_period"):
                    if row[name]:
                        err("disallowed_metric_for_channel",
                            f"판매 순위 채널에 콘텐츠 트렌드 지표 {name}를 섞으면 안 된다.",
                            index, name, channel)
            else:  # trend
                if not row["trend_metric"]:
                    err("missing_trend_metric", "틱톡 콘텐츠 트렌드는 trend_metric이 필수다.",
                        index, "trend_metric", channel)
                elif row["trend_metric"] not in ALLOWED_TREND_METRICS:
                    err("invalid_trend_metric",
                        f"허용되지 않은 trend_metric이다: {row['trend_metric']}",
                        index, "trend_metric", channel)
                if not row["trend_value"]:
                    err("missing_trend_value", "틱톡 콘텐츠 트렌드는 trend_value가 필수다.",
                        index, "trend_value", channel)
                if not row["trend_period"]:
                    err("missing_trend_period", "틱톡 콘텐츠 트렌드는 trend_period가 필수다.",
                        index, "trend_period", channel)
                elif not TREND_PERIOD_RE.match(row["trend_period"]):
                    err("invalid_trend_period",
                        f"trend_period는 7d 같은 형식이나 날짜 구간이어야 한다: {row['trend_period']}",
                        index, "trend_period", channel)
                for name in ("rank", "price", "rating", "review_count"):
                    if row[name]:
                        err("disallowed_metric_for_channel",
                            f"콘텐츠 트렌드 채널에 판매 지표 {name}를 섞으면 안 된다. "
                            "판매 순위로 오인할 수 있다.",
                            index, name, channel)

        # 순위 중복: 같은 channel과 category 안
        if isinstance(rank_value, int) and row["channel"] and row["category"]:
            key = (row["channel"], row["category"], rank_value)
            if key in seen_ranks:
                err("duplicate_rank",
                    f"같은 channel과 category 안에 rank {rank_value}가 중복됐다. "
                    f"먼저 나온 행은 {seen_ranks[key]}행이다.",
                    index, "rank", channel)
            else:
                seen_ranks[key] = index

    return issues


def validate_run(run: dict) -> list[Issue]:
    """수집기 실행 envelope 메타데이터를 검증한다."""
    issues: list[Issue] = []
    if not run:
        return issues
    status = clean(run.get("collector_status"))
    if status and status not in ("success", "partial", "failed"):
        issues.append(Issue("unknown_collector_status", "error",
                            f"허용되지 않은 collector_status다: {status}",
                            field="collector_status"))
    if status == "failed":
        message = clean(run.get("error_message")) or "수집기가 실패를 보고했다"
        issues.append(Issue("collector_failed", "error",
                            f"수집 실패로 게시를 중단하고 이전 성공 값을 유지한다. 사유: {message}",
                            field="collector_status"))
    if status == "partial":
        issues.append(Issue("collector_partial", "warning",
                            "수집기가 부분 성공을 보고했다. 누락 채널을 확인한다.",
                            field="collector_status"))
    failures = run.get("consecutive_failures")
    if failures not in (None, ""):
        try:
            if int(failures) < 0:
                raise ValueError
        except (TypeError, ValueError):
            issues.append(Issue("invalid_consecutive_failures", "error",
                                "consecutive_failures는 0 이상의 정수여야 한다.",
                                field="consecutive_failures"))
    for name in ("attempt_at", "started_at", "finished_at",
                 "last_success_at", "next_scheduled_at"):
        value = clean(run.get(name))
        if value and parse_datetime(value) is None:
            issues.append(Issue("invalid_date", "error",
                                f"envelope 날짜 형식이 올바르지 않다: {name}={value}",
                                field=name))
    return issues


def normalize_row(raw: dict) -> dict:
    row = {name: clean(raw.get(name)) for name in FIELDS}
    rank_value, _ = _number(row["rank"])
    price_value, _ = _number(row["price"])
    rating_value, _ = _number(row["rating"])
    review_value, _ = _number(row["review_count"])
    trend_value, _ = _number(row["trend_value"])
    return {
        "channel": row["channel"],
        "market": row["market"],
        "category": row["category"],
        "rank": rank_value if isinstance(rank_value, int) else None,
        "product_name": row["product_name"],
        "brand": row["brand"] or None,
        "price": price_value,
        "currency": row["currency"] or None,
        "rating": rating_value,
        "review_count": review_value if isinstance(review_value, int) else None,
        "trend_metric": row["trend_metric"] or None,
        "trend_value": trend_value,
        "trend_period": row["trend_period"] or None,
        "source_name": row["source_name"],
        "source_url": row["source_url"],
        "collected_at": row["collected_at"],
        "last_success_at": row["last_success_at"],
        "status": row["status"],
        "note": row["note"] or None,
        "collector_id": row["collector_id"] or CHANNELS.get(row["channel"], {}).get("collector_id"),
        "attempt_at": row["attempt_at"] or None,
        "next_scheduled_at": row["next_scheduled_at"] or None,
    }


def channel_summaries(rows: list[dict], run: dict, schedule: dict,
                      reference: datetime) -> list[dict]:
    """채널별 마지막 성공, 다음 예정, 신선도를 계산한다."""
    summaries = []
    present = []
    for row in rows:
        if row["channel"] in CHANNELS and row["channel"] not in present:
            present.append(row["channel"])
    # 수집기가 아직 아무 행도 못 낸 채널도 상태에는 남긴다.
    ordered = [name for name in CHANNELS if name in present]
    for channel in ordered:
        channel_rows = [r for r in rows if r["channel"] == channel]
        published = [r for r in channel_rows if r["status"] != "sample"]
        cfg = channel_schedule(schedule, channel)
        last_success_values = [parse_datetime(r["last_success_at"]) for r in published]
        last_success_values = [v for v in last_success_values if v]
        last_success = min(last_success_values) if last_success_values else None
        attempt_values = [parse_datetime(r["attempt_at"]) for r in channel_rows]
        attempt_values = [v for v in attempt_values if v]
        run_attempt = parse_datetime(run.get("attempt_at")) if run else None
        if run_attempt and clean(run.get("collector_id")) == CHANNELS[channel]["collector_id"]:
            attempt_values.append(run_attempt)
        last_attempt = max(attempt_values) if attempt_values else None
        row_next = [parse_datetime(r["next_scheduled_at"]) for r in channel_rows]
        row_next = [v for v in row_next if v]
        next_at = min(row_next) if row_next else next_scheduled_at(schedule, channel, reference)
        age_hours = None
        freshness = "no_data"
        if last_success:
            age_hours = round((reference - last_success).total_seconds() / 3600, 1)
            warn_hours = float(cfg.get("warn_after_hours", DEFAULT_WARN_HOURS))
            stale_hours = float(cfg.get("stale_after_hours", DEFAULT_STALE_HOURS))
            if age_hours > stale_hours:
                freshness = "stale"
            elif age_hours > warn_hours:
                freshness = "aging"
            else:
                freshness = "fresh"
        summaries.append({
            "channel": channel,
            "label": CHANNELS[channel]["label"],
            "group": CHANNELS[channel]["group"],
            "collector_id": CHANNELS[channel]["collector_id"],
            "schedule": {
                "interval_hours": cfg.get("interval_hours"),
                "run_times_kst": cfg.get("run_times_kst") or [],
                "timezone": schedule.get("timezone", "Asia/Seoul"),
                "enabled": bool(cfg.get("enabled", False)),
                "permission_status": cfg.get("permission_status"),
                "warn_after_hours": cfg.get("warn_after_hours", DEFAULT_WARN_HOURS),
                "stale_after_hours": cfg.get("stale_after_hours", DEFAULT_STALE_HOURS),
            },
            "last_success_at": iso(last_success),
            "last_attempt_at": iso(last_attempt),
            "next_scheduled_at": iso(next_at),
            "age_hours": age_hours,
            "freshness": freshness,
            "published_row_count": len(published),
            "sample_row_count": len(channel_rows) - len(published),
            "statuses": sorted({r["status"] for r in channel_rows}),
        })
    return summaries


def build_alert(state: str, issues: list[Issue], summaries: list[dict],
                run: dict, schedule: dict) -> dict:
    alert_cfg = schedule.get("alert") or {}
    threshold = int(alert_cfg.get("consecutive_failure_threshold", 2))
    try:
        consecutive = int(run.get("consecutive_failures") or 0)
    except (TypeError, ValueError):
        consecutive = 0
    stale_channels = [s["channel"] for s in summaries if s["freshness"] == "stale"]
    reasons = []
    if state == "failed" and alert_cfg.get("notify_on_validation_failure", True):
        reasons.append("검증 또는 수집 실패로 이전 성공 값을 유지 중")
    if stale_channels and alert_cfg.get("notify_on_stale", True):
        reasons.append("오래됨 기준을 넘은 채널이 있음: " + ", ".join(stale_channels))
    if consecutive >= threshold:
        reasons.append(f"연속 실패 {consecutive}회로 알림 기준 {threshold}회에 도달")
    should_alert = bool(reasons)
    return {
        "should_alert": should_alert,
        "level": "high" if state == "failed" else ("medium" if should_alert else "none"),
        "reasons": reasons,
        "channels_affected": sorted({i.channel for i in issues if i.channel}
                                    | set(stale_channels)),
        "consecutive_failures": consecutive,
        "consecutive_failure_threshold": threshold,
        "dedupe_key": f"ranking:{state}:{','.join(stale_channels) or 'none'}",
        "delivery": "스케줄러 알림 단계가 이 alert를 읽어 발송한다. 검증기는 직접 보내지 않는다.",
        "message": ("; ".join(reasons) if reasons else "알림 조건에 해당하지 않는다."),
    }


def build_output(loaded: LoadedInput, issues: list[Issue], schedule: dict,
                 reference: datetime, data_origin: str) -> dict:
    normalized = [normalize_row(row) for row in loaded.rows]
    published = [r for r in normalized if r["status"] != "sample"]
    samples = [r for r in normalized if r["status"] == "sample"]
    summaries = channel_summaries(normalized, loaded.run, schedule, reference)
    summary_by_channel = {s["channel"]: s for s in summaries}
    warnings = [i for i in issues if i.severity == "warning"]
    stale = any(s["freshness"] == "stale" for s in summaries)
    aging = any(s["freshness"] == "aging" for s in summaries) or bool(loaded.preserved_channels)
    state = "stale" if stale else ("aging" if aging else "ok")
    if data_origin == "auto":
        data_origin = "fixture" if samples else "collector"
    banner = None
    if stale or aging:
        oldest = min((s["last_success_at"] for s in summaries if s["last_success_at"]),
                     default=None)
        banner = {
            "level": "strong" if stale else "caution",
            "message": (f"마지막 성공 {oldest} 기준 값을 표시 중입니다. "
                        "수집 실패나 지연으로 이전 값을 유지하고 있어 최신 순위가 아닙니다."),
        }
        if loaded.preserved_channels:
            banner["message"] += (" 이전 값을 유지한 채널: "
                                  + ", ".join(CHANNELS[c]["label"] for c in loaded.preserved_channels)
                                  + " (이번 맥북 세션 수집 행 없음).")
    sections = []
    for group in GROUPS:
        channels = []
        for channel, meta in CHANNELS.items():
            if meta["group"] != group["id"]:
                continue
            items = [r for r in published if r["channel"] == channel]
            if meta["kind"] == "sales":
                items.sort(key=lambda r: (r["category"], r["rank"] if r["rank"] is not None else 10**9))
            else:
                items.sort(key=lambda r: (-(r["trend_value"] or 0), r["product_name"]))
            summary = summary_by_channel.get(channel)
            channels.append({
                "channel": channel,
                "label": meta["label"],
                "collector_id": meta["collector_id"],
                "last_success_at": summary["last_success_at"] if summary else None,
                "last_attempt_at": summary["last_attempt_at"] if summary else None,
                "next_scheduled_at": (summary["next_scheduled_at"] if summary
                                      else iso(next_scheduled_at(schedule, channel, reference))),
                "freshness": summary["freshness"] if summary else "no_data",
                "preserved_from_previous": channel in loaded.preserved_channels,
                "schedule": summary["schedule"] if summary else {
                    "interval_hours": channel_schedule(schedule, channel).get("interval_hours"),
                    "run_times_kst": channel_schedule(schedule, channel).get("run_times_kst") or [],
                    "enabled": bool(channel_schedule(schedule, channel).get("enabled", False)),
                    "permission_status": channel_schedule(schedule, channel).get("permission_status"),
                },
                "items": items,
            })
        sections.append({**group, "channels": channels})
    alert = build_alert(state, issues, summaries, loaded.run, schedule)
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": iso(reference),
        "reference_at": iso(reference),
        "data_origin": data_origin,
        "is_fixture": data_origin == "fixture",
        "publishable": data_origin == "collector",
        "status": {
            "state": state,
            "banner": banner,
            "warnings": [i.to_dict() for i in warnings],
            "alert": alert,
        },
        "sections": sections,
        "channels": summaries,
        "samples_excluded": {
            "count": len(samples),
            "note": "견본 행은 게시 섹션에 넣지 않는다. 아래 목록은 계약 확인용이다.",
            "items": samples,
        },
        "meta": {
            "row_count": len(normalized),
            "published_count": len(published),
            "sample_count": len(samples),
            "source_format": loaded.source_format,
            "run": loaded.run,
            "source_names": sorted({r["source_name"] for r in published}),
            "channel_row_counts": channel_row_counts(normalized),
            "merge": loaded.merge_info or None,
        },
    }


def build_status(state: str, issues: list[Issue], summaries: list[dict],
                 run: dict, schedule: dict, reference: datetime,
                 preserved_previous: bool, input_path: str,
                 output_path: str | None, data_origin: str,
                 merge: dict | None = None, row_counts: dict | None = None) -> dict:
    errors = [i.to_dict() for i in issues if i.severity == "error"]
    warnings = [i.to_dict() for i in issues if i.severity == "warning"]
    if state == "failed":
        banner = {
            "level": "strong",
            "message": ("수집 또는 검증 실패로 이전 성공 값을 표시 중입니다. "
                        "최신 순위가 아닙니다." if preserved_previous else
                        "수집 또는 검증에 실패했고 표시할 이전 성공 파일이 없습니다."),
        }
    elif state in ("stale", "aging"):
        oldest = min((s["last_success_at"] for s in summaries if s["last_success_at"]),
                     default=None)
        banner = {
            "level": "strong" if state == "stale" else "caution",
            "message": (f"마지막 성공 {oldest} 기준 값을 표시 중입니다. "
                        "이전 값을 유지하고 있어 최신 순위가 아닙니다."),
        }
        if merge and merge.get("preserved_channels"):
            banner["message"] += (" 이전 값을 유지한 채널: "
                                  + ", ".join(CHANNELS[c]["label"] for c in merge["preserved_channels"])
                                  + " (이번 맥북 세션 수집 행 없음).")
    else:
        banner = None
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": iso(reference),
        "reference_at": iso(reference),
        "state": state,
        "data_origin": data_origin,
        "is_fixture": data_origin == "fixture",
        "banner": banner,
        "failure_reasons": errors,
        "warnings": warnings,
        "alert": build_alert(state, issues, summaries, run, schedule),
        "preserved_previous": preserved_previous,
        "input_path": input_path,
        "output_path": output_path,
        "run": run,
        "channel_row_counts": row_counts or {},
        "merge": merge or None,
        "channels": summaries,
    }


def write_json_atomic(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(tmp_name, path)
    except BaseException:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def convert(input_path: Path, output_path: Path, status_path: Path | None,
            schedule: dict, reference: datetime, fail_on_stale: bool = False,
            data_origin: str = "auto", run_meta_path: Path | None = None,
            session_path: Path | None = None) -> tuple[int, dict]:
    """검증과 변환을 수행한다. 실패 시 output_path를 건드리지 않는다.

    session_path 를 주면 무료 수집 행과 맥북 세션 행(올리브영, 카카오선물하기)을 합친 뒤 변환한다.
    """
    if status_path and status_path.resolve() == output_path.resolve():
        raise ValueError("상태 파일과 출력 파일 경로가 같으면 안 된다")
    loaded = load_input(input_path, run_meta_path)
    merge_issues: list[Issue] = []
    if session_path is not None:
        loaded, merge_issues = merge_inputs(loaded, session_path, schedule, output_path)
    issues = validate_run(loaded.run) + validate_rows(
        loaded.rows, reference, schedule, fail_on_stale=fail_on_stale) + merge_issues
    normalized = [normalize_row(row) for row in loaded.rows]
    row_counts = channel_row_counts(normalized)
    summaries = channel_summaries(normalized, loaded.run, schedule, reference)
    resolved_origin = data_origin
    if resolved_origin == "auto":
        resolved_origin = "fixture" if any(r["status"] == "sample" for r in normalized) else "collector"
    errors = [i for i in issues if i.severity == "error"]
    if errors:
        preserved = output_path.exists()
        status = build_status("failed", issues, summaries, loaded.run, schedule,
                              reference, preserved, str(input_path),
                              str(output_path), resolved_origin,
                              merge=loaded.merge_info, row_counts=row_counts)
        if status_path:
            write_json_atomic(status_path, status)
        return 2, status
    output = build_output(loaded, issues, schedule, reference, resolved_origin)
    write_json_atomic(output_path, output)
    status = build_status(output["status"]["state"], issues, summaries, loaded.run,
                          schedule, reference, False, str(input_path),
                          str(output_path), resolved_origin,
                          merge=loaded.merge_info, row_counts=row_counts)
    if status_path:
        write_json_atomic(status_path, status)
    return 0, status


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="자동 수집기 출력 검증기와 화면용 JSON 변환기")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p):
        p.add_argument("input", type=Path, help="수집기 출력 CSV 또는 JSON")
        p.add_argument("--schedule", type=Path, default=None,
                       help="스케줄 설정 경로. 기본값은 같은 폴더 schedule.json")
        p.add_argument("--reference-at", default=None,
                       help="기준 시각 ISO 형식. 기본값은 현재 KST")
        p.add_argument("--fail-on-stale", action="store_true",
                       help="오래됨을 경고가 아니라 실패로 처리한다")
        p.add_argument("--run-meta", type=Path, default=None,
                       help="CSV 입력일 때 수집기 실행 메타데이터 JSON 경로")

    validate_parser = sub.add_parser("validate", help="검증만 하고 오류 목록을 출력한다")
    common(validate_parser)

    convert_parser = sub.add_parser("convert", help="검증 후 화면용 JSON으로 변환한다")
    common(convert_parser)
    convert_parser.add_argument("--out", type=Path, required=True, help="화면용 출력 JSON")
    convert_parser.add_argument("--status-out", type=Path, default=None, help="상태 JSON")
    convert_parser.add_argument("--session-input", type=Path, default=None,
                                help="맥북 세션 수집 행 파일(올리브영, 카카오선물하기). 주면 무료 수집 행과 합쳐 변환한다")
    convert_parser.add_argument("--data-origin", choices=["auto", "collector", "fixture"],
                                default="auto",
                                help="fixture 출력은 게시 금지 표시를 붙인다")

    args = parser.parse_args(argv)
    reference = parse_datetime(args.reference_at) if args.reference_at else datetime.now(KST)
    if reference is None:
        parser.error("--reference-at 형식이 올바르지 않다")
    schedule = load_schedule(args.schedule)
    try:
        if args.command == "validate":
            loaded = load_input(args.input, args.run_meta)
            issues = validate_run(loaded.run) + validate_rows(
                loaded.rows, reference, schedule, fail_on_stale=args.fail_on_stale)
            payload = {
                "ok": not any(i.severity == "error" for i in issues),
                "reference_at": iso(reference),
                "errors": [i.to_dict() for i in issues if i.severity == "error"],
                "warnings": [i.to_dict() for i in issues if i.severity == "warning"],
            }
            print(json.dumps(payload, ensure_ascii=False, indent=2))
            return 0 if payload["ok"] else 2
        code, status = convert(args.input, args.out, args.status_out, schedule,
                               reference, fail_on_stale=args.fail_on_stale,
                               data_origin=args.data_origin, run_meta_path=args.run_meta,
                               session_path=args.session_input)
        print(json.dumps(status, ensure_ascii=False, indent=2))
        return code
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False),
              file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
