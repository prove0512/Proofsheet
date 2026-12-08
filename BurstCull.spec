# PyInstaller 설정 — scripts/build_app.sh 가 사용한다.
# 파이썬과 PySide6를 앱 안에 묶어서, 더블클릭으로 실행되는 BurstCull.app 을 만든다.
# Mac: ExifTool은 Homebrew로 설치된 것을 찾아 쓴다. Windows: 빌드 후 dist/BurstCull/exiftool/ 에 넣는다 (GitHub Actions).
import sys

a = Analysis(
    ["app.py"],
    pathex=["."],
    excludes=["PIL", "pytest", "tkinter"],   # 앱 실행엔 필요 없는 것
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="BurstCull",
          console=False, argv_emulation=False)
coll = COLLECT(exe, a.binaries, a.datas, name="BurstCull")
if sys.platform == "darwin":
  app = BUNDLE(
    coll,
    name="BurstCull.app",
    bundle_identifier="local.burstcull",
    info_plist={
        "CFBundleShortVersionString": "0.1",
        "NSHighResolutionCapable": True,
        # 앱 아이콘에 폴더를 끌어다 놓으면 열리도록
        "CFBundleDocumentTypes": [{
            "CFBundleTypeName": "Folder",
            "CFBundleTypeRole": "Viewer",
            "LSItemContentTypes": ["public.folder"],
        }],
    },
)
