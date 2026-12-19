"""Language codes as tools write them. Kept apart so that any module can use it without import cycles."""

from __future__ import annotations

# ISO 639-2 has two codes for some languages; tools may write either one.
_LANG_ALIASES = {
    "alb": "sqi", "arm": "hye", "baq": "eus", "bur": "mya", "chi": "zho", "cze": "ces", "dut": "nld",
    "fre": "fra", "geo": "kat", "ger": "deu", "gre": "ell", "ice": "isl", "mac": "mkd", "mao": "mri",
    "may": "msa", "per": "fas", "rum": "ron", "slo": "slk", "tib": "bod", "wel": "cym",
}


def _lang(code: str | None) -> str:
    c = (code or "und").strip().lower() or "und"
    return _LANG_ALIASES.get(c, c)
