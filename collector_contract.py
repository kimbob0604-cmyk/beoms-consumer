"""자동 수집기 인터페이스 계약.

실제 출처 접근 코드는 이 시범 폴더에 두지 않는다. 실제 소스 쪽
수집기가 이 계약을 구현해 공통 스키마 행과 실행 envelope를
출력하면, ranking_input.py가 검증, 변환, 저장, 상태와 알림
지시 생성을 맡고 화면 렌더러가 출력 JSON을 읽는다.

수집기는 허용된 공식 경로나 서면 허용이 확인된 출처만 사용한다.
permission_status가 permitted가 아니면 run이 실행을 거부한다.
제품 데이터 하드코딩으로 수집 완료를 흉내 내면 안 된다.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from ranking_input import CHANNELS, FIELDS, iso, next_scheduled_at


@dataclass
class CollectorRun:
    collector_id: str
    run_id: str
    attempt_at: datetime
    collector_status: str = "success"  # success, partial, failed 중 하나
    consecutive_failures: int = 0
    last_success_at: datetime | None = None
    next_scheduled_at: datetime | None = None
    error_message: str = ""
    started_at: datetime | None = None
    finished_at: datetime | None = None

    def to_dict(self) -> dict:
        return {
            "collector_id": self.collector_id,
            "run_id": self.run_id,
            "attempt_at": iso(self.attempt_at),
            "started_at": iso(self.started_at or self.attempt_at),
            "finished_at": iso(self.finished_at or self.attempt_at),
            "collector_status": self.collector_status,
            "consecutive_failures": self.consecutive_failures,
            "last_success_at": iso(self.last_success_at),
            "next_scheduled_at": iso(self.next_scheduled_at),
            "error_message": self.error_message,
        }


def build_envelope(run: CollectorRun, rows: list[dict]) -> dict:
    """수집기 출력 envelope를 만든다. 행은 공통 필드만 남긴다."""
    clean_rows = [{name: row.get(name, "") for name in FIELDS} for row in rows]
    return {
        "schema_version": 1,
        "contract": "collector_output_envelope",
        "run": run.to_dict(),
        "rows": clean_rows,
    }


@dataclass
class BaseCollector(ABC):
    """채널 수집기 공통 인터페이스.

    하위 클래스는 fetch_rows에서 허용된 출처를 읽어 공통 스키마
    행 목록을 반환한다. 스케줄러가 schedule.json의 시각에 맞춰
    run을 호출하고, 반환된 envelope를 검증기에 넘긴다.
    """

    collector_id: str
    channels: list[str]
    schedule: dict = field(default_factory=dict)

    def permission_status(self, channel: str) -> str:
        cfg = (self.schedule.get("channels") or {}).get(channel) or {}
        return cfg.get("permission_status") or "확인 필요"

    def check_permission(self) -> None:
        blocked = [c for c in self.channels if self.permission_status(c) != "permitted"]
        if blocked:
            raise PermissionError(
                "허용 확인 전이라 수집을 실행하지 않는다: " + ", ".join(blocked))

    @abstractmethod
    def fetch_rows(self, attempt_at: datetime) -> list[dict]:
        """허용된 출처에서 공통 스키마 행을 가져온다."""
        raise NotImplementedError

    def run(self, attempt_at: datetime, consecutive_failures: int = 0) -> dict:
        self.check_permission()
        unknown = [c for c in self.channels if c not in CHANNELS]
        if unknown:
            raise ValueError("등록되지 않은 채널이다: " + ", ".join(unknown))
        rows = self.fetch_rows(attempt_at)
        next_at = None
        for channel in self.channels:
            candidate = next_scheduled_at(self.schedule, channel, attempt_at)
            if candidate and (next_at is None or candidate < next_at):
                next_at = candidate
        run = CollectorRun(
            collector_id=self.collector_id,
            run_id=attempt_at.strftime("%Y%m%dT%H%M%z") + "-" + self.collector_id,
            attempt_at=attempt_at,
            collector_status="success" if rows else "failed",
            consecutive_failures=0 if rows else consecutive_failures + 1,
            last_success_at=attempt_at if rows else None,
            next_scheduled_at=next_at,
            error_message="" if rows else "수집 결과가 비어 있다",
        )
        return build_envelope(run, rows)
