@echo off
rem Starts the live demo WITH the SIMULATED-data pipeline model loaded.
rem Its flood labels are made up by a rule; the page says so. It only shows the pipeline.
call "%~dp0Run-FloodFront-Live.cmd" --risk-model "floodfront_risk\simulated\simulated_flood_model.json" %*
