# -*- mode: python ; coding: utf-8 -*-
import subprocess
from pathlib import Path


def _tkdnd_datas():
    """Return tkinterdnd2 tkdnd runtime files as data (keeps Tcl + dylib together)."""
    out = []
    try:
        import tkinterdnd2  # noqa: F401
        pkg_dir = Path(tkinterdnd2.__file__).resolve().parent
        tkdnd_root = pkg_dir / 'tkdnd'
        if tkdnd_root.exists():
            # Bundle both classic Tcl8 and Tcl9 arm64 variants if present.
            for variant in ('osx-arm64', 'osx-arm64-tcl9'):
                src_dir = tkdnd_root / variant
                if not src_dir.exists():
                    continue
                for src in src_dir.rglob('*'):
                    if src.is_file():
                        out.append((str(src), f'tkinterdnd2/tkdnd/{variant}'))
    except Exception:
        pass
    return out

a = Analysis(
    ['srt_viewer.py'],
    pathex=[],
    binaries=[],
    datas=_tkdnd_datas(),
    hiddenimports=['mercantile', 'requests', 'PIL', 'tkinterdnd2'],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=['psutil'],
    noarchive=False,
    optimize=0,
)

# Drop any binaries that don't match arm64
def _arch(path):
    try:
        return set(subprocess.check_output(
            ['lipo', '-archs', path], stderr=subprocess.DEVNULL
        ).decode().split())
    except Exception:
        return {'arm64'}

a.binaries = [(n, p, k) for n, p, k in a.binaries if 'arm64' in _arch(p)]

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='DJI SRT Viewer',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    # Tk handles Finder open events; bootloader emulation can crash Tk on macOS.
    argv_emulation=False,
    target_arch='arm64',
    codesign_identity=None,
    entitlements_file=None,
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name='DJI SRT Viewer',
)
app = BUNDLE(
    coll,
    name='DJI SRT Viewer.app',
    icon=None,
    bundle_identifier='com.microconcepts.dji-srt-viewer',
    info_plist={
        'CFBundleDisplayName': 'DJI SRT Viewer',
        'CFBundleName': 'DJI SRT Viewer',
        'CFBundleDocumentTypes': [
            {
                'CFBundleTypeName': 'SRT Subtitle File',
                'CFBundleTypeRole': 'Viewer',
                'CFBundleTypeExtensions': ['srt', 'SRT'],
                'LSItemContentTypes': ['com.microconcepts.dji-srt-viewer.srt'],
                'LSHandlerRank': 'Owner',
            },
        ],
        'UTImportedTypeDeclarations': [
            {
                'UTTypeIdentifier': 'com.microconcepts.dji-srt-viewer.srt',
                'UTTypeDescription': 'SRT Subtitle File',
                'UTTypeConformsTo': ['public.text'],
                'UTTypeTagSpecification': {
                    'public.filename-extension': ['srt'],
                    'public.mime-type': 'application/x-subrip',
                },
            },
        ],
    },
)
