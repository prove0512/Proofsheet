"""셀렉 작업 한 번(= 폴더 하나를 열어 고르는 과정)의 상태와 동작.

화면(Qt)을 전혀 모르는 순수 파이썬 클래스다.
UI는 '사용자가 F를 눌렀다' → session.mark(PICK) 처럼 이 클래스의 메서드만 부른다.
그래서 화면 없이도 테스트할 수 있고, 나중에 UI를 바꿔도 이 로직은 그대로 쓴다.

- 현재 위치: 전체 사진을 그룹 순서대로 한 줄로 늘어놓은 목록에서의 번호(pos)
- 모든 변경은 즉시 DB에 저장되고, 되돌리기(undo) 기록이 남는다.
"""
from __future__ import annotations

from dataclasses import dataclass

from core.library import Library
from core.models import PICK, REJECT, UNDECIDED, Burst, Photo


@dataclass
class Change:
    """되돌리기용 기록 한 건."""
    kind: str            # 'state' | 'rating' | 'tag_add' | 'tag_remove'
    photo: Photo
    old: object          # 이전 값 (tag 계열은 태그 이름)


class Session:
    def __init__(self, lib: Library, auto_advance: bool = True):
        self.lib = lib
        self.auto_advance = auto_advance
        self.bursts: list[Burst] = []
        self.photos: list[Photo] = []
        self.pos = 0
        self._group_of: list[int] = []      # 사진 번호 → 그룹 번호(self.bursts 의 index)
        self._undo: list[list[Change]] = []
        self._last_pick: dict[int, Photo] = {}  # 그룹 번호 → 마지막으로 Pass 준 사진 (A/B 비교 기준)
        self.stopped_at_end = False             # 자동 넘김이 그룹 끝이라 멈췄는지 (화면 알림용)
        self.reload()

    # ---------- 불러오기 ----------

    def reload(self) -> None:
        """DB에서 다시 읽는다. 보고 있던 사진 위치는 유지."""
        current = self.current.stem if self.photos else None
        self.bursts = self.lib.bursts()
        self.photos = [p for b in self.bursts for p in b.photos]
        self._group_of = [gi for gi, b in enumerate(self.bursts) for _ in b.photos]
        self.pos = 0
        if current:
            for i, p in enumerate(self.photos):
                if p.stem == current:
                    self.pos = i
                    break

    # ---------- 현재 위치 ----------

    @property
    def current(self) -> Photo | None:
        return self.photos[self.pos] if self.photos else None

    @property
    def group_index(self) -> int:
        return self._group_of[self.pos] if self.photos else 0

    @property
    def burst(self) -> Burst | None:
        return self.bursts[self.group_index] if self.photos else None

    @property
    def index_in_group(self) -> int:
        b = self.burst
        return b.photos.index(self.current) if b else 0

    def group_range(self, gi: int | None = None) -> range:
        """그룹 gi 의 사진들이 전체 목록에서 차지하는 번호 범위."""
        gi = self.group_index if gi is None else gi
        start = self._group_of.index(gi)
        return range(start, start + len(self.bursts[gi]))

    # ---------- 이동 ----------

    def go(self, pos: int) -> bool:
        """pos 로 이동. 실제로 움직였으면 True."""
        if not self.photos:
            return False
        pos = max(0, min(pos, len(self.photos) - 1))
        moved = pos != self.pos
        self.pos = pos
        return moved

    def go_photo(self, photo: Photo) -> bool:
        return self.go(self.photos.index(photo))

    def move(self, delta: int) -> bool:
        return self.go(self.pos + delta)

    def step(self, delta: int) -> str:
        """A/D: 연사 그룹 안에서는 끝에서 처음으로 돌고(그룹을 벗어나지 않음), 단독 사진은 이웃 사진으로.

        돌려주는 값: 'moved' | 'wrapped'(그룹 끝에서 처음으로 돎) | 'none'
        """
        b = self.burst
        if b is None:
            return "none"
        n = len(b.photos)
        if n <= 1:
            return "moved" if self.move(delta) else "none"
        i = self.index_in_group + delta
        wrapped = not 0 <= i < n
        self.go(self.group_range().start + i % n)
        return "wrapped" if wrapped else "moved"

    def at_group_end(self) -> bool:
        b = self.burst
        return b is not None and len(b.photos) > 1 and self.index_in_group == len(b.photos) - 1

    def next_undecided(self) -> bool:
        """현재 다음부터 처음 나오는 미정 사진으로 (끝까지 없으면 처음부터 다시 찾음)."""
        n = len(self.photos)
        for k in range(1, n + 1):
            i = (self.pos + k) % n
            if self.photos[i].state == UNDECIDED:
                return self.go(i)
        return False

    def reference(self) -> Photo | None:
        """A/B 비교의 왼쪽 사진: 이 그룹에서 마지막으로 Pass 준 사진 → 다른 Pass 사진 → 그룹 첫 장."""
        b = self.burst
        if b is None:
            return None
        if len(b.photos) < 2:                       # 단독 사진: 앞쪽에서 가장 가까운 Pass (없으면 뒤쪽)
            before = [p for p in self.photos[:self.pos] if p.state == PICK]
            if before:
                return before[-1]
            return next((p for p in self.photos[self.pos + 1:] if p.state == PICK), None)
        last = self._last_pick.get(self.group_index)
        if last is not None and last.state == PICK and last is not self.current:
            return last
        picks = [p for p in b.photos if p.state == PICK and p is not self.current]
        if last is not None and last.state == PICK:
            return last
        if picks:
            return picks[-1]
        return next(p for p in b.photos if p is not self.current)

    def move_group(self, delta: int) -> bool:
        """이웃 그룹의 첫 사진으로."""
        if not self.photos:
            return False
        gi = max(0, min(self.group_index + delta, len(self.bursts) - 1))
        return self.go(self.group_range(gi).start)

    # ---------- 셀렉 ----------

    def mark(self, state: str) -> None:
        """현재 사진을 Pass/Fail/미정으로. auto_advance 면 다음 사진으로."""
        p = self.current
        if p is None:
            return
        if p.state != state:
            self._push([Change("state", p, p.state)])
            self.lib.set_state([p], state)
        if state == PICK:
            self._last_pick[self.group_index] = p
        self.stopped_at_end = False
        if self.auto_advance and state != UNDECIDED:
            if self.at_group_end():
                self.stopped_at_end = True      # 연사 그룹 끝에서는 넘어가지 않음 (G로 마무리)
            else:
                self.move(1)

    def toggle_mark(self, state: str) -> None:
        """이미 그 상태면 미정으로 (같은 키를 다시 누르면 취소)."""
        p = self.current
        if p is not None and p.state == state:
            self._push([Change("state", p, p.state)])
            self.lib.set_state([p], UNDECIDED)
        else:
            self.mark(state)

    def fail_rest(self) -> int:
        """이 그룹에서 아직 미정인 사진을 전부 Fail 하고 다음 그룹으로. 바꾼 장수를 돌려준다."""
        b = self.burst
        if b is None:
            return 0
        rest = [p for p in b.photos if p.state == UNDECIDED]
        if rest:
            self._push([Change("state", p, p.state) for p in rest])
            self.lib.set_state(rest, REJECT)
        self.move_group(1)
        return len(rest)

    def rate(self, stars: int) -> None:
        """별점. 같은 별점을 다시 누르면 0으로."""
        p = self.current
        if p is None:
            return
        new = 0 if p.rating == stars else stars
        self._push([Change("rating", p, p.rating)])
        self.lib.set_rating([p], new)

    # ---------- 태그 ----------

    def add_tag(self, tag: str, photos: list[Photo] | None = None) -> int:
        photos = [p for p in (photos or [self.current]) if p is not None and tag not in p.tags]
        if photos:
            self._push([Change("tag_add", p, tag) for p in photos])
            self.lib.add_tag(photos, tag)
        return len(photos)

    def toggle_group_tag(self, tag: str) -> tuple[bool, int]:
        """그룹 전체에: 모두 갖고 있으면 모두에서 떼고, 아니면 없는 사진에만 붙인다. (붙였는지, 바뀐 장수)"""
        b = self.burst
        if b is None:
            return False, 0
        if all(tag in p.tags for p in b.photos):
            self._push([Change("tag_remove", p, tag) for p in b.photos])
            self.lib.remove_tag(list(b.photos), tag)
            return False, len(b.photos)
        return True, self.add_tag(tag, photos=list(b.photos))

    def toggle_tag(self, tag: str) -> bool:
        """현재 사진에 태그가 있으면 떼고 없으면 붙인다. 붙였으면 True."""
        p = self.current
        if p is None:
            return False
        if tag in p.tags:
            self._push([Change("tag_remove", p, tag)])
            self.lib.remove_tag([p], tag)
            return False
        self.add_tag(tag)
        return True

    def known_tags(self) -> list[str]:
        return self.lib.all_tag_names()

    # ---------- 되돌리기 ----------

    def _push(self, changes: list[Change]) -> None:
        self._undo.append(changes)
        del self._undo[:-200]           # 최근 200번까지만 기억

    def undo(self) -> Photo | None:
        """마지막 동작을 되돌리고, 그 대상 사진으로 이동한다."""
        if not self._undo:
            return None
        changes = self._undo.pop()
        for c in changes:
            if c.kind == "state":
                self.lib.set_state([c.photo], c.old)
            elif c.kind == "rating":
                self.lib.set_rating([c.photo], c.old)
            elif c.kind == "tag_add":
                self.lib.remove_tag([c.photo], c.old)
            elif c.kind == "tag_remove":
                self.lib.add_tag([c.photo], c.old)
        target = changes[0].photo
        self.go_photo(target)
        return target

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    # ---------- 통계 ----------

    def counts(self) -> dict[str, int]:
        return {s: sum(p.state == s for p in self.photos) for s in (PICK, REJECT, UNDECIDED)}

    def groups_done(self) -> int:
        """미정 사진이 하나도 없는 그룹 수."""
        return sum(all(p.state != UNDECIDED for p in b.photos) for b in self.bursts)
