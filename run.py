"""실행 진입점: python run.py  (기본 포트 8000, 변경: python run.py 5050)"""
import os
import sys

from app import create_app

app = create_app()

if __name__ == "__main__":
    debug = os.getenv("FLASK_DEBUG", "1") == "1"
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.getenv("PORT", "8000"))
    app.run(host="127.0.0.1", port=port, debug=debug)
