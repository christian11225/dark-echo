#!/usr/bin/env python3
"""Dark Echo — development entry point.

Production runs via systemd + uvicorn directly:
    uvicorn app.main:app --host 0.0.0.0 --port 8096
"""
import os
import uvicorn

if __name__ == "__main__":
    uvicorn.run(
        "app.main:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8096")),
        reload=False,
    )
