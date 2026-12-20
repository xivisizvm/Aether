@echo off
title Aether
cd /d E:\Aether
call .venv\Scripts\activate.bat
python orb_server.py
pause
