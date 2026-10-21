# tools

Helper scripts for development and release of `horizon_mon`.
They are not part of the extension and are not packed into the MKP.

All scripts run on the Checkmk server as site user. They work on the
installed extension (`~/local`), not on the Git checkout. Copy them to the
server to run them.

Both Python scripts expect this line in the first 40 lines of every `.py`
and `.ps1` file, including the PowerShell plugin:

```
# Version X.Y.Z - Checkmk 2.4 and 2.5 / <API note>
```

## set_version.py

Sets the common version number in the file headers (12 files; also
`Project-Id-Version` in the `.po`). Line endings and BOM stay unchanged.
Dry run by default. The file list is fixed in the script.

```bash
python3 set_version.py --check
python3 set_version.py 0.2.0 --apply
```

| Option | Meaning |
| --- | --- |
| `version` | New version, e.g. `0.2.0`. Required unless `--check` is used |
| `--apply` | Write the changes (default is dry run) |
| `--check` | Show versions only; exit code 1 if inconsistent or a file is missing |
| `--base PATH` | Site home directory (default `~`) |

## set_platform_header.py

Sets the platform text (`Checkmk 2.4 and 2.5`) and optionally the version
in the header version line. The text after the `/` is kept. Each file is
backed up first and verified afterwards; on error the backup is restored.
The `.po` is only reported, never changed.

```bash
python3 set_platform_header.py --version 0.2.0 --check
python3 set_platform_header.py --version 0.2.0 --apply
```

| Option | Meaning |
| --- | --- |
| `--root PATH` | Folder to scan (default `~/local`) |
| `--version X.Y.Z` | Also set / expect this version |
| `--platform TEXT` | Platform text (default `Checkmk 2.4 and 2.5`) |
| `--apply` | Write the changes (default is dry run) |
| `--check` | Like dry run, but exit code 1 if a file would change |
| `--backup-dir PATH` | Backup folder (default `~/horizon_mon_header_backup_<time>`), must be outside `--root` |

Exit codes: 0 ok, 1 `--check` found differences, 2 error.

## export_all.sh

Writes all extension files (Bakery config, check plugins, rulesets,
graphing, PowerShell plugin, `.po`) with path and code block into one
Markdown file. No options.

```bash
./export_all.sh
```

Output: `/tmp/horizon_mon_<version>_all.md`. The file name is set in the
script (`OUT=`) and must be adjusted for each release. Needs LF line
endings and the execute bit.

## compile language file after changes

compile the multisite.mo if add / fix translation in horizon_mon.po

```bash
msgfmt -c --statistics horizon_mon.po -o multisite.mo && ls -l multisite.mo


cmk -R
omd restart apache
```