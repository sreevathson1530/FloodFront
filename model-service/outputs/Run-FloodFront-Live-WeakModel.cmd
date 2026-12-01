@echo off
rem Starts the live demo WITH the weak-label demo model loaded.
rem Trained on news reports 2020-2026 + Urban Observatory 2026 reports + proxy dry hours.
rem The page labels it "Weak-label demo model ... not validated".
call "%~dp0Run-FloodFront-Live.cmd" --risk-model "floodfront_risk\weak_data\news_weak_flood_model.json" %*
