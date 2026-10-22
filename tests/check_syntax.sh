#!/usr/bin/env bash
# File: tests/check_syntax.sh
# Run as site user. Default root: ~/local, override: ./check_syntax.sh /path/to/local
set -uo pipefail

ROOT="${1:-$HOME/local}"
FAILED=0
CHECKED=0

if [[ ! -d "$ROOT" ]]; then
    echo "ERROR: Directory not found: $ROOT" >&2
    exit 2
fi

echo "Checking horizon_mon syntax in: $ROOT"
echo "Python: $(python3 --version 2>&1)"

# Python: compile() only parses, writes no .pyc files
while IFS= read -r -d '' file; do
    CHECKED=$((CHECKED + 1))
    if python3 -c 'import sys; compile(open(sys.argv[1], "rb").read(), sys.argv[1], "exec")' "$file"; then
        echo "OK   Python: ${file#"$ROOT"/}"
    else
        echo "FAIL Python: ${file#"$ROOT"/}" >&2
        FAILED=1
    fi
done < <(find "$ROOT" -type f -name '*.py' -path '*horizon_mon*' -not -path '*/__pycache__/*' -print0)

# Bash scripts (only if tools/ exists inside ROOT)
while IFS= read -r -d '' file; do
    CHECKED=$((CHECKED + 1))
    if bash -n "$file"; then
        echo "OK   Bash: ${file#"$ROOT"/}"
    else
        echo "FAIL Bash: ${file#"$ROOT"/}" >&2
        FAILED=1
    fi
done < <(find "$ROOT" -type f -name '*.sh' -path '*horizon_mon*' -print0)

# gettext catalog
while IFS= read -r -d '' file; do
    CHECKED=$((CHECKED + 1))
    if command -v msgfmt >/dev/null 2>&1; then
        if msgfmt -c --statistics "$file" -o /dev/null; then
            echo "OK   gettext: ${file#"$ROOT"/}"
        else
            echo "FAIL gettext: ${file#"$ROOT"/}" >&2
            FAILED=1
        fi
    else
        echo "WARN msgfmt not installed, skipped: ${file#"$ROOT"/}" >&2
    fi
done < <(find "$ROOT" -type f -name '*.po' -path '*horizon_mon*' -print0)

# PowerShell: optional, usually not available on the Linux site
while IFS= read -r -d '' file; do
    if command -v pwsh >/dev/null 2>&1; then
        CHECKED=$((CHECKED + 1))
        if pwsh -NoProfile -Command '$e=$null;$t=$null;[void][System.Management.Automation.Language.Parser]::ParseFile($args[0],[ref]$t,[ref]$e);if($e.Count){$e|%{Write-Error $_.Message};exit 1}' "$file"; then
            echo "OK   PowerShell: ${file#"$ROOT"/}"
        else
            echo "FAIL PowerShell: ${file#"$ROOT"/}" >&2
            FAILED=1
        fi
    else
        echo "WARN pwsh not installed, skipped: ${file#"$ROOT"/}" >&2
    fi
done < <(find "$ROOT" -type f -name '*.ps1' -path '*horizon_mon*' -print0)

if ((FAILED)); then
    echo "Syntax checks FAILED ($CHECKED files checked)."
    exit 1
fi
echo "All syntax checks passed ($CHECKED files checked)."
