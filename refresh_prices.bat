@echo off
REM Wafir - read everyday groceries at every store now and save the prices to the shared memory.
REM The cloud server uses these saved prices for stores that refuse cloud servers (Carrefour, noon).
cd /d "%~dp0"
call .venv\Scripts\activate
if not exist data mkdir data
echo ==== %date% %time% ==== >> data\refresh.log
python cli.py refresh-prices >> data\refresh.log 2>&1

echo Done. See data\refresh.log
