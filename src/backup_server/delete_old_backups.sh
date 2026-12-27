#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 2 || ( $# -gt 3 && $# -ne 7 ) ]]; then
    echo "Usage: $0 <name> <backup_dir> [log_file [<daily> <weekly> <monthly> <yearly>]]"
    exit 1
fi

NAME_SNAPSHOT=$1
DIR_BACKUP=$2
DIR_SNAPSHOT="${DIR_BACKUP%/}/${NAME_SNAPSHOT}"

# Accept an explicit log path from the caller (backup_task.py passes this so
# the file lands where the email reporter expects it).  Fall back to the old
# location inside the snapshot directory when called standalone.
FILE_LOG="${3:-${DIR_SNAPSHOT}/remove_old.log}"
POLICY=("${@:4}")

mkdir -p "$DIR_SNAPSHOT"
# The task's folder keeps the log of the last retention, also when the caller
# removes its own
KEEP_FILE=""
on_exit() {
    [[ -z "$KEEP_FILE" ]] || rm -f -- "$KEEP_FILE"
    [[ "$FILE_LOG" == "${DIR_SNAPSHOT}/remove_old.log" ]] \
        || cp -- "$FILE_LOG" "${DIR_SNAPSHOT}/remove_old.log" || true
}
trap on_exit EXIT
echo "===== Retention $NAME_SNAPSHOT $(date) =====" > "$FILE_LOG"

# Only the dated folders are snapshots. Anything else, such as the folder of a
# backup in progress (.in-progress-<date>), is left alone.
list_all_dirs() {
    find "$DIR_SNAPSHOT" -mindepth 1 -maxdepth 1 -type d \
        | sed 's|.*/||' \
        | { grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' || true; }
}

ALL_DIRS=$(list_all_dirs)

if [[ -z "$ALL_DIRS" ]]; then
    echo "No backups found, nothing to clean" >> "$FILE_LOG"
    exit 0
fi

# The snapshots a rule keeps. The rules are in retention.py, which the pages use as well;
# without numbers it takes the defaults.
list_kept() {
    printf '%s\n' "$ALL_DIRS" | python3 -I "$(dirname -- "$0")/retention.py" "${POLICY[@]}"
}

# Removes a folder. A folder in it without write permission gets it first, as rm
# cannot empty it when Mnemosynce does not run as root. Only folders: a file can
# be shared with other snapshots, its permissions too.
discard() {  # <folder>
    rm -rf -- "$1" 2>/dev/null && return
    find "$1" -type d ! -perm -700 -exec chmod u+rwx {} \;
    rm -rf -- "$1"
}

KEEP_FILE=$(mktemp)

list_kept > "$KEEP_FILE"

if [[ ! -s "$KEEP_FILE" ]]; then
    echo "WARNING: keep list is empty, skipping deletion" | tee -a "$FILE_LOG" >&2
    exit 1
fi

# The pinned snapshots stay as well, whatever the rules; when that cannot be read, this fails
python3 -I "$(dirname -- "$0")/pins.py" list "$DIR_SNAPSHOT" >> "$KEEP_FILE"
LC_ALL=C sort -u -o "$KEEP_FILE" "$KEEP_FILE"

echo "Keeping:" >> "$FILE_LOG"
cat "$KEEP_FILE" >> "$FILE_LOG"
echo "Determining backups to delete..." >> "$FILE_LOG"

TO_DELETE=$(echo "$ALL_DIRS" | { grep -vxFf "$KEEP_FILE" || true; })

if [[ -z "$TO_DELETE" ]]; then
    echo "Nothing to delete" >> "$FILE_LOG"
else
    echo "$TO_DELETE" | while read -r file_to_delete; do
        echo "Removing $file_to_delete" >> "$FILE_LOG"
        FULL_PATH="$DIR_SNAPSHOT/$file_to_delete"
        if [[ -n "$file_to_delete" && -d "$FULL_PATH" && "$FULL_PATH" == "$DIR_SNAPSHOT/"* ]]; then
            # It loses its date first: when the removal is cut short, by a restart,
            # what is left does not look like a whole snapshot,
            # and the next backup removes it (see backup.sh)
            removing="$DIR_SNAPSHOT/.in-progress-$file_to_delete"
            mv -- "$FULL_PATH" "$removing"
            discard "$removing"
        fi
    done
fi

echo "Retention complete" >> "$FILE_LOG"
