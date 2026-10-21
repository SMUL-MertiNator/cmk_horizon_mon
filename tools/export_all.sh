#!/bin/bash
cd ~
FENCE=$(printf '\140\140\140')
OUT=/tmp/horizon_mon_0.2.0_all.md
: > "$OUT"
for f in \
  local/lib/python3/cmk/base/cee/plugins/bakery/horizon_mon_bakery_config.py \
  local/lib/python3/cmk_addons/plugins/horizon_mon/agent_based/*.py \
  local/lib/python3/cmk_addons/plugins/horizon_mon/rulesets/*.py \
  local/lib/python3/cmk_addons/plugins/horizon_mon/graphing/*.py \
  local/share/check_mk/agents/windows/plugins/horizon_mon_pool_usage.ps1 \
  local/share/check_mk/locale/packages/horizon_mon/de/LC_MESSAGES/horizon_mon.po
do
  case "$f" in
    *.py)  lang=python ;;
    *.ps1) lang=powershell ;;
    *)     lang=text ;;
  esac
  {
    echo "===== $f ====="
    echo "${FENCE}${lang}"
    cat "$f"
    echo "${FENCE}"
    echo
  } >> "$OUT"
done