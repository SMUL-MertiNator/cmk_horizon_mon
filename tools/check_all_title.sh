#!/bin/bash
python3 - <<'EOF'
import ast, gettext, pathlib
base = pathlib.Path.home() / "local"
mo = base / "share/check_mk/locale/packages/horizon_mon/de/LC_MESSAGES/multisite.mo"
cat = gettext.GNUTranslations(open(mo, "rb"))._catalog
files = list((base / "lib/python3/cmk_addons/plugins/horizon_mon").glob("rulesets/*.py")) \
      + list((base / "lib/python3/cmk_addons/plugins/horizon_mon").glob("graphing/*.py"))
for f in sorted(files):
    for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name)
                and n.func.id in ("Title", "Help", "Label", "Message")
                and n.args and isinstance(n.args[0], ast.Constant)
                and isinstance(n.args[0].value, str)
                and n.args[0].value not in cat):
            print(f"{f.name}:{n.lineno}: {n.args[0].value[:70]}")
EOF

