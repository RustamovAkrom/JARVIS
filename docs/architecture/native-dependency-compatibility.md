# Native dependency compatibility audit

## Current release target

The current Windows x64 release dependency set has a documented minimum of
**SSE4.1** because it packages the prebuilt CTranslate2 runtime through
`faster-whisper`. The upstream CTranslate2 hardware support documentation says
its prebuilt x86-64 binaries require at least SSE4.1 and dispatch AVX, AVX2, or
AVX-512 kernels where available. Therefore the reported Athlon II X4 645 does
not meet the current release's documented CPU floor, regardless of NumPy's
baseline.

The release workflow asks pip to build NumPy 2.5.5 from source with
`-Dcpu-baseline=none`. NumPy's official 2.5 documentation describes `none` as a
way to target older x86 CPUs without baseline SIMD while retaining optimized
runtime-dispatched code paths. This build setting is appropriate to investigate
the reported NumPy crash, but the final NumPy extension still needs binary
inspection and execution on legacy hardware or a suitable emulator before
claiming it works there.

## Dependency inventory

| Component | Release inclusion / use | Known CPU floor or behavior | Verification state |
|---|---|---|---|
| NumPy | Required; imported in `main.py` and media/audio features | Release asks for `cpu-baseline=none`; SIMD dispatch remains enabled per NumPy build options | Configuration present; packaged binary and legacy execution unverified |
| CTranslate2 | Required transitively by `faster-whisper`; collected in `JARVIS.spec` | Upstream documents SSE4.1 minimum for prebuilt x86-64 binaries; AVX family kernels are dispatched | Upstream constraint identified; exact bundled DLL/import behavior not validated on SSE4.1-less CPU |
| OpenCV (`cv2`) | Required by release requirements and startup probe; used by vision features | OpenCV's build reference documents SSE3 as the default x86-64 baseline for a source build and runtime dispatch for selected kernels; that does not prove the exact PyPI wheel's baseline | Wheel build configuration and packaged DLLs require inspection |
| PyQt6 / QtWebEngine | Required by the desktop UI; Qt is probed at startup | Qt documents Windows x86-64 support but the reviewed platform page does not specify a CPU instruction floor; QtWebEngine also brings Chromium binaries | Exact wheel and bundled DLL floors unverified |
| PyAV / FFmpeg | Required; packaged media/audio feature | The reviewed project dependency declaration does not establish a minimum CPU ISA for this wheel and its FFmpeg DLLs | Exact wheel and bundled DLL floors unverified |
| MediaPipe | Declared in `pyproject.toml`, omitted from `requirements.txt` core install, and imported dynamically by the optional push-up plugin | Not currently established as part of the normal Windows release from `requirements.txt`; package declaration is inconsistent | Reconcile dependency metadata and inspect actual release contents |
| Other native modules | CTranslate2 and Playwright assets are explicitly collected; PyInstaller analyzes dynamic package imports | Native ISA requirements depend on each wheel/build and transitive DLL | Must be inventoried from the actual `dist/JARVIS` output |

OpenCV's upstream build reference says the default x86-64 baseline is SSE3 and
shows that optional dispatched kernels can be selected at runtime. The current
audit does not infer that a particular `opencv-python` wheel was built with
those defaults. Likewise, Qt's supported-configuration page establishes an
x86-64 platform target but does not settle the extension-level ISA minimum.

## Startup probe

`core/startup_compat.py` uses only the standard library in the parent process
and imports NumPy, QtCore, OpenCV, PyAV, and CTranslate2 in a disposable child.
It detects a Windows `0xC000001D` exit and shows an actionable compatibility
message before the desktop imports its native stack. Focused fake-process tests
cover clean exit, missing modules, timeout, and illegal-instruction status.
This mechanism validates imports, not all later native execution paths, model
initialization, or every packaged DLL. It currently does not identify which
module caused an abnormal process exit.

## Remaining release checks

- Inspect PE imports and machine code in the final distribution, especially
  NumPy, CTranslate2, OpenCV, Qt/QtWebEngine, and FFmpeg DLLs.
- Record the exact wheel versions and build configuration in release artifacts.
- Execute the packaged probe and representative NumPy/OpenCV/audio operations
  on SSE4.1-capable and pre-SSE4.1 environments.
- Decide whether JARVIS will officially require SSE4.1 or whether CTranslate2
  will be built and tested with a lower baseline. Do not advertise the Athlon II
  as supported until the full release dependency set passes that validation.

## Upstream references

- [NumPy 2.5 CPU build options](https://numpy.org/doc/stable/reference/simd/build-options.html)
- [NumPy 2.5 CPU/SIMD build guide](https://numpy.org/doc/stable/building/cpu_simd.html)
- [CTranslate2 hardware support](https://github.com/OpenNMT/CTranslate2/blob/master/docs/hardware_support.md)
- [CTranslate2 build options](https://github.com/OpenNMT/CTranslate2/blob/master/docs/installation.md#build-options)
- [OpenCV configuration reference](https://legacy-docs.opencv.org/4.x/db/d05/tutorial_config_reference.html)
- [Qt for Windows supported configurations](https://doc.qt.io/qt-6/windows.html)
