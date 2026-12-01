"""支持 ``python3 -m museum_update.handover ...`` 直接调用馆际移交 CLI。"""
from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
