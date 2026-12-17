"""Recoverable file replacement with a persistent journal (spec §12).

Never assumes cross-drive or network moves are atomic. The sequence is:

1. ``staged``   copy the verified output next to the original under a hidden
                name, hashing while copying, then re-read the copy and compare.
                An output that already waits in that folder is only renamed.
2. ``checked``  confirm the original has not changed since the job started.
3. ``swapped``  rename original -> hidden backup name (same folder, so this is a
                rename, not a copy), then rename staged -> final name.
4. ``finalised`` depending on the protection mode, move the backup to the
                recovery folder (verified copy) or delete it. It is deleted only
                while the new file is in place with the size it should have.

Each step is written to a JSON journal *before* it runs. On startup,
``recover_all`` rolls any unfinished journal back (before the swap) or
forward (after the swap), so a crash or power cut never leaves the user
without a working file.

Hardlinks: we always create a new file and rename over the path; the old inode
(and any other hardlink, such as a seeding torrent) is left untouched.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import shutil
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, dataclass
from pathlib import Path

from .converted import DEFAULT_SUFFIX

CHUNK = 8 * 1024 * 1024


class ReplaceError(RuntimeError):
    pass


class SourceChanged(ReplaceError):
    pass


@dataclass
class Journal:
    id: str
    job_id: int
    original: str
    output: str
    staged: str
    backup: str
    final: str
    mode: str  # auto_recovery | auto_replace | manual_approval (approved)
    recovery_dir: str | None
    source_size: int
    source_mtime_ns: int
    step: str = "started"
    started: float = 0.0
    output_size: int | None = None  # None: written by an older version


# Told how far it is: the part done (0-1), the seconds left if known, and a short line of text.
Progress = Callable[[float, int | None, str], None]


class _Meter:
    """Progress of a copy: first writing it, then reading it back. Each is half of the bar."""

    def __init__(self, size: int, progress: Progress | None, what: str = "the new file into place"):
        self.size, self.progress = size, progress
        self.begin(f"Copying {what}", 0)

    def begin(self, label: str, half: int) -> None:
        self.label, self.half, self.done, self.start = label, half, 0, time.monotonic()
        self.add(0)

    def add(self, count: int) -> None:
        self.done += count
        if not self.progress or not self.size:
            return
        seconds = time.monotonic() - self.start
        speed = self.done / seconds if seconds > 1 else 0
        to_go = self.size * (2 - self.half) - self.done
        text = f"{self.label}: {self.done / 2**30:.1f} of {self.size / 2**30:.1f} GB"
        self.progress(min(1.0, (self.half + self.done / self.size) / 2), round(to_go / speed) if speed else None,
                      text + (f", {speed / 1e6:.0f} MB/s" if speed else ""))


def _sha256_copy(src: str, dst: str, meter: _Meter) -> str:
    h = hashlib.sha256()
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            b = fi.read(CHUNK)
            if not b:
                break
            h.update(b)
            fo.write(b)
            meter.add(len(b))
        fo.flush()
        os.fsync(fo.fileno())
    return h.hexdigest()


def sha256_file(path: str, meter: _Meter | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(CHUNK)
            if not b:
                break
            h.update(b)
            if meter:
                meter.add(len(b))
    return h.hexdigest()


def verified_copy(src: str, dst: str, progress: Progress | None = None, what: str = "the new file into place") -> None:
    """Copy and prove the destination is byte-identical."""
    meter = _Meter(os.path.getsize(src), progress, what)
    digest = _sha256_copy(src, dst, meter)
    meter.begin("Checking the copy", 1)
    if os.path.getsize(dst) != os.path.getsize(src) or sha256_file(dst, meter) != digest:
        try:
            os.remove(dst)
        finally:
            raise ReplaceError(f"verification of copied file failed: {dst}")


def verified_move(src: str, dst: str, progress: Progress | None = None, what: str = "the file") -> None:
    """Move across volumes safely: rename if possible, else verified copy then delete."""
    if os.path.exists(dst):
        raise FileExistsError(dst)
    try:
        os.rename(src, dst)  # same volume: atomic rename
        return
    except OSError:
        pass  # different volume or share: fall back to verified copy
    verified_copy(src, dst, progress, what)
    os.remove(src)


class Replacer:
    def __init__(self, journal_dir: Path):
        self.journal_dir = Path(journal_dir)
        self.journal_dir.mkdir(parents=True, exist_ok=True)

    def _write(self, j: Journal) -> None:
        p = self.journal_dir / f"{j.id}.json"
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(asdict(j)), encoding="utf-8")
        os.replace(tmp, p)

    def _step(self, j: Journal, step: str) -> None:
        j.step = step
        self._write(j)

    def _done(self, j: Journal) -> None:
        (self.journal_dir / f"{j.id}.json").unlink(missing_ok=True)

    @staticmethod
    def hidden(path: str, tag: str) -> str:
        p = Path(path)
        return str(p.with_name(f".{p.name}.mediaopt-{tag}"))

    def replace(self, job_id: int, original: str, output: str, mode: str,
                source_size: int, source_mtime_ns: int, recovery_dir: str | None = None,
                library_root: str | None = None, progress: Progress | None = None) -> dict:
        if mode not in ("auto_recovery", "auto_replace", "manual_approval"):
            raise ReplaceError(f"mode {mode} does not replace originals")
        orig = Path(original)
        final = str(orig.with_suffix(Path(output).suffix))
        j = Journal(
            id=uuid.uuid4().hex, job_id=job_id, original=original, output=output,
            staged=self.hidden(final, "staged"), backup=self.hidden(original, "original"),
            final=final, mode=mode, recovery_dir=recovery_dir,
            source_size=source_size, source_mtime_ns=source_mtime_ns, started=time.time(),
            output_size=os.path.getsize(output),
        )
        if final != original and os.path.exists(final):
            raise ReplaceError(f"a different file already exists at {final}")
        self._write(j)
        try:
            # 1. staged next to the original: a rename if it is there already, else a verified copy
            if os.path.normcase(os.path.dirname(output)) == os.path.normcase(os.path.dirname(j.staged)):
                os.rename(output, j.staged)
            else:
                verified_copy(output, j.staged, progress)
            self._step(j, "staged")
            # 2. original unchanged?
            st = os.stat(original)
            if st.st_size != source_size or st.st_mtime_ns != source_mtime_ns:
                raise SourceChanged("original changed during processing; replacement cancelled")
            self._step(j, "checked")
            # 3. swap (renames within one folder)
            self._step(j, "swapping")
            os.replace(original, j.backup)
            os.replace(j.staged, final)
            if os.path.getsize(final) != j.output_size:
                raise ReplaceError(f"the new file is not complete at {final}")
            self._step(j, "swapped")
        except BaseException:
            self._rollback(j)
            raise
        result = self._finalise(j, library_root, progress)
        return result

    def _finalise(self, j: Journal, library_root: str | None = None, progress: Progress | None = None) -> dict:
        kept = None
        if os.path.exists(j.backup):
            complete = os.path.exists(j.final) and j.output_size in (None, os.path.getsize(j.final))
            if j.mode == "auto_replace" and complete:
                if not _delete(j.backup):  # the journal stays, so the next start tries again
                    return {"final": j.final, "recovery_copy": None, "not_deleted": j.backup}
            else:
                rdir = Path(j.recovery_dir or Path(j.original).parent / ".mediaopt-recovery")
                if library_root and not j.recovery_dir:
                    rel = os.path.relpath(j.original, library_root)
                    rdir = Path(library_root) / ".mediaopt-recovery" / Path(rel).parent
                rdir.mkdir(parents=True, exist_ok=True)
                kept = str(rdir / f"{time.strftime('%Y%m%d-%H%M%S')}-{Path(j.original).name}")
                verified_move(j.backup, kept, progress, "the original to the recovery folder")
        self._step(j, "finalised")
        Path(j.output).unlink(missing_ok=True)
        self._done(j)
        return {"final": j.final, "recovery_copy": kept}

    def _rollback(self, j: Journal) -> None:
        # Restore original if it was moved aside, and drop the staged copy.
        if not os.path.exists(j.original) and os.path.exists(j.backup):
            if os.path.exists(j.final) and j.final != j.original:
                os.remove(j.final)
            os.replace(j.backup, j.original)
        if os.path.exists(j.staged):
            if os.path.exists(j.output):
                os.remove(j.staged)
            else:  # it was renamed, not copied
                os.rename(j.staged, j.output)
        self._done(j)

    def _finish_later(self, j: Journal, actions: list[dict]) -> None:
        # Without a job id: the job was finished before, only its original was still in use.
        left = self._finalise(j).get("not_deleted")
        actions.append({"action": f"the old original cannot be deleted yet: {left}"} if left else
                       {"job_id": j.job_id, "action": "rolled forward"})

    def recover_all(self) -> list[dict]:
        """Resolve journals left by a crash. Returns what was done for the event log."""
        actions = []
        for p in sorted(self.journal_dir.glob("*.json")):
            try:
                j = Journal(**json.loads(p.read_text(encoding="utf-8")))
            except (ValueError, TypeError):
                actions.append({"journal": p.name, "action": "unreadable journal left in place"})
                continue
            if j.step in ("swapped", "finalised"):
                self._finish_later(j, actions)
            elif j.step == "swapping":
                # Crash between the two renames: if staged still exists the swap did not
                # complete; restore the original.
                if os.path.exists(j.staged) or not os.path.exists(j.final):
                    self._rollback(j)
                    actions.append({"job_id": j.job_id, "action": "rolled back"})
                else:
                    j.step = "swapped"
                    self._finish_later(j, actions)
            else:
                self._rollback(j)
                actions.append({"job_id": j.job_id, "action": "rolled back"})
        return actions


def _delete(path: str, tries: int = 4) -> bool:
    """Delete a file that may be read-only, or still open in a player or on a server."""
    for n in range(tries):
        try:
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except OSError:
            with contextlib.suppress(OSError):
                os.chmod(path, 0o666)
            if n + 1 < tries:
                time.sleep(0.5 * n)
    return False


def place_separate_output(original: str, output: str, ending: str = DEFAULT_SUFFIX,
                          progress: Progress | None = None) -> str:
    """Separate-output mode: keep both files; the new one gets an ending such as " - converted"."""
    o = Path(original)
    dest = o.with_name(f"{o.stem}{ending}{Path(output).suffix}")
    n = 1
    while dest.exists():
        dest = o.with_name(f"{o.stem}{ending}-{n}{Path(output).suffix}")
        n += 1
    tmp = Replacer.hidden(str(dest), "staged")
    try:
        verified_copy(output, tmp, progress)
        os.replace(tmp, dest)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    with contextlib.suppress(OSError):  # the caller may try again; the copy is safe
        os.remove(output)
    return str(dest)


def free_space_ok(path: str, needed: int, margin: float = 1.1) -> bool:
    try:
        return shutil.disk_usage(path).free >= needed * margin
    except OSError:
        return False
