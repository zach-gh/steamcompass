"""Shared strict streaming JSON validator; no backend sees discarded tokens.

8192-byte input windows, <=128KiB captured record, and <=128KiB decoded key
tracking (charged conservatively as UTF-32 plus overhead) across <=16 frames.
Exceeding key tracking is fatal: duplicate detection is exact, never probabilistic.
"""

import codecs
import json
import math
import re
from collections.abc import Callable, Iterator
from decimal import Decimal
from typing import Any, NoReturn, Protocol

from steamcompass.records import ValidationError


class Reader(Protocol):
    def read(self, size: int = -1) -> bytes: ...


class NumericMaterializationError(ValidationError):
    """Valid JSON grammar cannot be represented safely by the typed backend."""


class QualificationStop(Exception):
    """Fixed resource-stop labels shared with historical qualification callers."""


SAFE_STRING = re.compile(rb'[^"\\\x00-\x1f]+')
DIGITS = re.compile(rb"[0-9]+")
SPACE = re.compile(rb"[ \t\r\n]+")
LIMIT = 128 * 1024


class Reports:
    def __init__(
        self,
        source: Reader,
        *,
        limit: int = LIMIT,
        maximum: int = 5_000_000,
        exclusions: int = 1000,
        monitor: Callable[[], None] = lambda: None,
        depth: int = 16,
    ) -> None:
        self.max_depth = depth
        self.monitor = monitor
        self.read_bytes = 0
        self.source = source
        self.limit = limit
        self.maximum = maximum
        self.exclusions = exclusions
        self.buf = b""
        self.pos = 0
        self.depth = 0
        self.record_bytes = 0
        self.capture: bytearray | None = None
        self.active = False
        self.key_bytes = 0
        self.stats: dict[str, Any] = dict(
            encountered=0,
            materialized=0,
            oversized=0,
            syntax_failures=0,
            numeric_failures=0,
            largest_ordinary_bytes=0,
            oversized_min_bytes=None,
            oversized_max_bytes=None,
        )

    @staticmethod
    def invalid() -> NoReturn:
        raise ValidationError("invalid quarantine JSON")

    def peek(self) -> int | None:
        if self.pos == len(self.buf):
            self.buf = self.source.read(8192)
            self.pos = 0
            self.read_bytes += len(self.buf)
            if self.read_bytes >= 1024 * 1024:
                self.monitor()
                self.read_bytes = 0
        return self.buf[self.pos] if self.pos < len(self.buf) else None

    def take(self, n: int = 1) -> bytes:
        data = self.buf[self.pos : self.pos + n]
        if len(data) != n:
            self.invalid()
        self.pos += n
        if self.active:
            self.record_bytes += n
            if self.capture is not None:
                if self.record_bytes <= self.limit:
                    self.capture.extend(data)
                else:
                    self.capture = None
                    if self.stats["oversized"] >= self.exclusions:
                        raise QualificationStop("oversized exclusion count exceeded")
        return data

    def expect(self, value: int) -> None:
        if self.peek() != value:
            self.invalid()
        self.take()

    def whitespace(self) -> None:
        while self.peek() in (32, 9, 10, 13):
            match = SPACE.match(self.buf, self.pos)
            assert match is not None
            self.take(match.end() - self.pos)

    def string(self, *, key: bool = False) -> tuple[str, int] | None:
        self.expect(34)
        decoder = codecs.getincrementaldecoder("utf-8")("strict")
        encoded = bytearray(b'"') if key else None
        try:
            while True:
                ch = self.peek()
                if ch is None:
                    self.invalid()
                match = SAFE_STRING.match(self.buf, self.pos)
                if match:
                    data = self.take(match.end() - self.pos)
                    decoder.decode(data)
                else:
                    decoder.decode(b"", final=True)
                    data = self.take()
                    if ch == 34:
                        if encoded is not None:
                            encoded.extend(data)
                            value = json.loads(encoded)
                            assert isinstance(value, str)
                            cost = 80 + 4 * len(value)
                            if self.key_bytes + cost > LIMIT:
                                raise QualificationStop("duplicate-key tracking ceiling exceeded")
                            return value, cost
                        return None
                    if ch != 92:
                        self.invalid()
                    esc = self.peek()
                    if esc is None or esc not in b'"\\/bfnrtu':
                        self.invalid()
                    data += self.take()
                    if esc == 117:
                        for _ in range(4):
                            h = self.peek()
                            if h is None or h not in b"0123456789abcdefABCDEF":
                                self.invalid()
                            data += self.take()
                if encoded is not None:
                    if len(encoded) + len(data) > LIMIT:
                        raise QualificationStop("duplicate-key tracking ceiling exceeded")
                    encoded.extend(data)
        except UnicodeDecodeError:
            self.invalid()

    def digits(self) -> None:
        if (ch := self.peek()) is None or not 48 <= ch <= 57:
            self.invalid()
        while (ch := self.peek()) is not None and 48 <= ch <= 57:
            match = DIGITS.match(self.buf, self.pos)
            assert match is not None
            self.take(match.end() - self.pos)

    def value(self) -> None:
        ch = self.peek()
        if ch in (123, 91):
            self.depth += 1
            if self.depth > self.max_depth:
                raise ValidationError("report nesting exceeded")
            obj = ch == 123
            end = 125 if obj else 93
            self.take()
            self.whitespace()
            keys: set[str] = set()
            charged = 0
            try:
                if self.peek() != end:
                    while True:
                        if obj:
                            key_result = self.string(key=True)
                            assert key_result is not None
                            key, cost = key_result
                            if key in keys:
                                raise ValidationError("duplicate report field")
                            keys.add(key)
                            self.key_bytes += cost
                            charged += cost
                            self.whitespace()
                            self.expect(58)
                            self.whitespace()
                        self.value()
                        self.whitespace()
                        if self.peek() == end:
                            break
                        self.expect(44)
                        self.whitespace()
                self.expect(end)
            finally:
                self.key_bytes -= charged
            self.depth -= 1
        elif ch == 34:
            self.string()
        elif ch in (116, 102, 110):
            for c in {116: b"true", 102: b"false", 110: b"null"}[ch]:
                self.expect(c)
        elif ch is not None and (ch == 45 or 48 <= ch <= 57):
            if ch == 45:
                self.take()
            if self.peek() == 48:
                self.take()
            else:
                self.digits()
            if self.peek() == 46:
                self.take()
                self.digits()
            if self.peek() in (101, 69):
                self.take()
                if self.peek() in (43, 45):
                    self.take()
                self.digits()
        else:
            self.invalid()

    def __iter__(self) -> Iterator[dict[str, Any] | None]:
        try:
            self.whitespace()
            self.expect(91)
            self.depth = 1
            self.whitespace()
            if self.peek() != 93:
                while True:
                    self.stats["encountered"] += 1
                    if self.stats["encountered"] > self.maximum:
                        raise QualificationStop("record count limit exceeded")
                    if self.peek() != 123:
                        raise ValidationError("report object required")
                    self.active = True
                    self.record_bytes = 0
                    self.capture = bytearray()
                    self.value()
                    self.active = False
                    if self.capture is None:
                        self.stats["oversized"] += 1
                        for name, fn in [
                            ("oversized_min_bytes", min),
                            ("oversized_max_bytes", max),
                        ]:
                            old = self.stats[name]
                            self.stats[name] = (
                                self.record_bytes if old is None else fn(old, self.record_bytes)
                            )
                        if self.stats["oversized"] > self.exclusions:
                            raise QualificationStop("oversized exclusion count exceeded")
                        yield None
                    else:
                        self.stats["largest_ordinary_bytes"] = max(
                            self.stats["largest_ordinary_bytes"], self.record_bytes
                        )
                        try:
                            record = json.loads(
                                self.capture, parse_int=bounded_int, parse_float=finite_float
                            )
                        except (ValueError, OverflowError):
                            self.stats["numeric_failures"] += 1
                            raise NumericMaterializationError(
                                "unsafe materialized numeric value"
                            ) from None
                        assert isinstance(record, dict)
                        self.stats["materialized"] += 1
                        self.capture = None
                        yield record
                    self.whitespace()
                    if self.peek() == 93:
                        break
                    self.expect(44)
                    self.whitespace()
            self.expect(93)
            self.depth = 0
            self.whitespace()
            if self.peek() is not None:
                self.invalid()
        except NumericMaterializationError:
            raise
        except ValidationError:
            self.stats["syntax_failures"] += 1
            raise

    def accepted(self) -> bool:
        # Integer comparison: evaluate only after complete archive/trailer validation.
        return bool(
            self.stats["oversized"] <= self.exclusions
            and (self.stats["oversized"] * 1000 <= self.stats["encountered"])
        )


def bounded_int(value: str) -> int:
    # Fixed application numeric contract, independent of Python's mutable int digit setting.
    if len(value.lstrip("-")) > 19:
        raise ValueError("integer magnitude")
    result = int(value)
    if not -(2**63) <= result < 2**63:
        raise ValueError("integer magnitude")
    return result


def finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result) or (result == 0 and Decimal(value) != 0):
        raise ValueError("nonfinite number")
    return result
