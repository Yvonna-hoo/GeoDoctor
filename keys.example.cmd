@echo off
rem ============================================================
rem  Copy this file to  keys.local.cmd  and fill in your keys.
rem  keys.local.cmd is git-ignored and never committed.
rem ============================================================

rem ---- primary channel: competition platform (issued by organizer) ----
set "GEO_LLM_BASE_URL=https://b-smile.shec.edu.cn/v1"
set "GEO_LLM_API_KEY=PUT-YOUR-KEY-HERE"
set "GEO_LLM_MODEL=deepseek-v4-flash"

rem ---- fallback channel: optional, used when primary times out ----
set "GEO_LLM_FALLBACK_BASE_URL=https://api.deepseek.com"
set "GEO_LLM_FALLBACK_API_KEY=PUT-YOUR-FALLBACK-KEY-HERE"
set "GEO_LLM_FALLBACK_MODEL=deepseek-v4-flash"
