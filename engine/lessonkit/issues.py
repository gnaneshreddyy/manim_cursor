"""One shape for every fault, so a person or a model can act on it."""

from __future__ import annotations

from dataclasses import asdict, dataclass

FIXES = {
    "off_frame": "Move it inside the frame, shorten it, or use self.place(mob, zone).",
    "text_overlap": "Move one of them, or hide the first before showing the second.",
    "line_through_text": "Move the text clear of the line, or wrap it in backed(...) and show it last.",
    "text_covered": "Show the text after the filled shape, or move it away.",
    "text_too_small": "Use a larger size, shorter text or a wider zone.",
    "too_much_text": "Hide finished text or say it in the narration instead.",
    "wrong_measurement": "The drawing disagrees with the maths. Fix the geometry, not the expected value.",
    "missing_measurement": "Call the matching self.measure_... method inside the named beat.",
    "missing_object": "Show it with self.show(name, mob), using the exact name from the spec.",
    "dead_air": "Shorten run_time values, or split the beat and give it more narration.",
}


@dataclass(frozen=True)
class Issue:
    stage: str  # plan, maths, code, run, layout, teaching, or system if the check itself failed
    code: str
    message: str
    line: int | None = None
    beat: str | None = None
    time: float | None = None

    @property
    def fix(self) -> str | None:
        return FIXES.get(self.code)

    def as_dict(self) -> dict:
        return {**asdict(self), "fix": self.fix}

    def __str__(self) -> str:
        where = ", ".join(
            part
            for part in (
                f"line {self.line}" if self.line else "",
                f"beat {self.beat}" if self.beat else "",
                f"{self.time:.1f}s" if self.time is not None else "",
            )
            if part
        )
        text = f"[{self.stage}/{self.code}] {self.message}" + (f" ({where})" if where else "")
        return text + (f"\n    fix: {self.fix}" if self.fix else "")
