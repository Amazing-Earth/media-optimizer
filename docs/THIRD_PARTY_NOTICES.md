# Third-party notices

## External programs (not bundled, invoked as separate executables)
| Program | Licence | Notes |
|---|---|---|
| HandBrakeCLI | GPL-2.0 | https://handbrake.fr — invoked via its documented CLI, never modified or linked |
| FFmpeg / FFprobe | LGPL-2.1+ or GPL depending on build | https://ffmpeg.org — check the licence of the build you install |
| MKVToolNix (mkvmerge, mkvpropedit) | GPL-2.0 | https://mkvtoolnix.download. Only used to keep Dolby Vision and HDR10+ with a graphics card. Installed with winget if it is missing |

## External programs in the setup
Unchanged official Windows builds, run as separate programs. Version and checksum are in `scripts/build-installer.ps1`.

| Program | Licence | Notes |
|---|---|---|
| dovi_tool 2.3.4 | MIT, Copyright (c) 2026 quietvoid | https://github.com/quietvoid/dovi_tool. Reads and writes Dolby Vision data |
| hdr10plus_tool 1.7.2 | MIT, Copyright (c) 2026 quietvoid | https://github.com/quietvoid/hdr10plus_tool. Reads and writes HDR10+ data |

The MIT licence of both:

> Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.

## Libraries
| Package | Licence |
|---|---|
| FastAPI, Starlette, Pydantic | MIT |
| Uvicorn | BSD-3-Clause |
| ffsubsync (subtitle sync, run as a separate process) | MIT |
| pysubs2, srt, rich, markdown-it-py, mdurl, future, charset-normalizer, webrtcvad-wheels | MIT |
| keyring, jaraco.classes, jaraco.context, jaraco.functools, more-itertools, anyio, h11 | MIT |
| HTTPX, httpcore, idna, pywin32-ctypes | BSD-3-Clause |
| certifi | MPL-2.0 |
| auditok (used by ffsubsync) | GPL-3.0 |
| pywin32 | PSF-2.0 |
| PyInstaller (start-up code in the packaged program) | GPL-2.0-or-later with an exception for packaged programs |
| ffmpeg-python, watchdog | Apache-2.0 |
| faust-cchardet | MPL-1.1 or GPL-2.0+ or LGPL-2.1+ |
| chardet | 0BSD |
| tqdm | MPL-2.0 and MIT |
| NumPy | BSD-3-Clause (bundles code under 0BSD, MIT, Zlib and CC0-1.0) |
| React, React Router | MIT |
| Vite, Tailwind CSS | MIT |
| lucide-react | ISC |

## Online services
Missing subtitles can be downloaded from [OpenSubtitles.com](https://opensubtitles.com) with the user's own account. They can also come from [SubSource.net](https://subsource.net), with the user's own key, or through the user's own Plex server. These services give access, not a licence to the subtitles: see [OPENSUBTITLES.md](OPENSUBTITLES.md).

No code from other media-optimisation projects has been copied. If code is later reused from GPL-3.0 projects (Optimisarr, Compressarr, Unmanic), it will be attributed here.
