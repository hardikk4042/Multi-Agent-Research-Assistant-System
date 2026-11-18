#!/usr/bin/env python3
"""
Start the Multi-Agent Research Assistant backend server.
"""
import subprocess
import sys
import os

if __name__ == "__main__":
    os.chdir(os.path.dirname(__file__))
    cmd = [
        sys.executable, "-m", "uvicorn",
        "backend.main:app",
        "--host", "0.0.0.0",
        "--port", "8000",
        "--reload",
    ]
    print("🚀 Starting ResearchMind backend on http://localhost:8000")
    subprocess.run(cmd)
