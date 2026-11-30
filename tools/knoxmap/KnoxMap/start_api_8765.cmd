@echo off
set PORT=8765
set KNOXBUILD_WORKERS=16
set KNOX_ROOM_SOLVER_PROCESSES=2
set KNOXMAP_NO_MOD_TILES=1
set PYTHONUNBUFFERED=1
cd /d C:\Users\Administrator\Projects\springfield-pz\tools\knoxmap\KnoxMap
.venv\Scripts\python.exe -u app.py >> logs\api-8765.out.log 2>> logs\api-8765.err.log
