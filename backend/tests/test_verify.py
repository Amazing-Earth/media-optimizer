"""Track, crop and HDR comparison rules used when verifying an output."""
import pytest

from mediaopt.engines import verify
from mediaopt.engines.ffprobe import AudioTrack, MediaInfo, SubtitleTrack


def audio(lang="eng", channels=6, **kw):
    kw.setdefault("default", False)
    return AudioTrack(codec="ac3", profile=None, channels=channels, language=lang, **kw)


def sub(lang="eng", forced=False, **kw):
    return SubtitleTrack(codec="subrip", language=lang, forced=forced, default=False, **kw)


def tracks(kind, source, out):
    res = verify.VerifyResult(ok=True)
    verify._compare_tracks(res, kind, source, out)
    return res


def test_identical_tracks_pass_without_warnings():
    res = tracks("audio", [audio("fre", title="VF")], [audio("fra", title="VF")])  # same language, two codes
    assert res.ok and not res.warnings


@pytest.mark.parametrize("out", [[audio("rus"), audio("eng")], [audio("eng"), audio("rus", channels=2)],
                                 [audio("eng"), audio(None)]])
def test_wrong_order_channels_or_lost_language_fails(out):
    assert not tracks("audio", [audio("eng"), audio("rus")], out).ok


def test_names_flags_and_odd_language_tags_only_warn():
    res = tracks("audio", [audio("en-US", default=True, forced=True)], [audio(None, default=True, title="Stereo")])
    assert res.ok and len(res.warnings) == 3
    res = tracks("subtitle", [sub("ger", forced=True)], [sub("ger")])
    assert res.ok and res.warnings == ["subtitle track 1 'forced' flag lost"]
    assert not tracks("subtitle", [sub("ger")], [sub("eng")]).ok


@pytest.mark.parametrize("size, ok, warns", [((3840, 2160), True, 0), ((3840, 2076), True, 1), ((2880, 2160), True, 1),
                                             ((3600, 2025), False, 0), ((1920, 1080), False, 0)])
def test_crop_passes_with_warning_but_scaling_fails(size, ok, warns):
    res = verify.VerifyResult(ok=True)
    verify._check_resolution(res, MediaInfo(width=3840, height=2160), MediaInfo(width=size[0], height=size[1]))
    assert (res.ok, len(res.warnings)) == (ok, warns)


def test_hdr_metadata_changes_warn():
    src = {"max_content": 577.0, "max_average": 512.0, "max_luminance": 4000.0, "red_x": 0.68}
    res = verify.VerifyResult(ok=True)
    verify._compare_hdr(res, src, dict(src))
    assert not res.warnings
    verify._compare_hdr(res, src, {**src, "max_content": 485.0, "max_average": 429.0})
    assert res.ok and res.warnings == ["HDR MaxCLL/MaxFALL changed: 577/512 -> 485/429"]
    res.warnings.clear()
    verify._compare_hdr(res, src, {"max_content": 577.0, "max_average": 512.0})
    assert res.warnings == ["HDR mastering display metadata changed"]
