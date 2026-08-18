#!/usr/bin/env python3
"""실행 진입점.

- 그냥 실행(더블클릭)하면 창이 뜨고, 창을 못 띄우면 콘솔 모드로 넘어갑니다.
- PyInstaller 로 exe 를 만들 때도 이 파일을 진입점으로 씁니다.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cheongyak.cli import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
