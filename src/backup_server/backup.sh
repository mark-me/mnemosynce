#!/usr/bin/env bash
set -euo pipefail

if [[ $# -lt 3 || $# -gt 4 ]]; then
    echo "Usage: $0 <name> <backup_dir> <source_dir> [log_file]"
    exit 1
fi

NAME_SNAPSHOT=$1
DIR_BACKUP=$2
DIR_SOURCE=$3
# The log of this run alone, where the report email looks for it (backup_task.py
# passes it). It goes into backup.log in the task's folder as well, which keeps
# the log of every run; without it, only there.
FILE_LOG_RUN=${4:-}

# Every ssh fails instead of asking for a password nobody types, and gives up
# connecting after 10 seconds: a host that is off must not hold the backup until
# the system's TCP timeout.
SSH_OPTIONS=(-o BatchMode=yes -o ConnectTimeout=10)

# The ssh command for rsync -e, with SSH_OPTIONS and, given one, the SSH config.
# rsync splits the -e command on spaces, but keeps a single- or double-quoted
# part together (it does not understand backslashes). Quote the config path so
# a path with spaces reaches ssh as one -F argument.
rsync_ssh_command() {
    local config=$1 base="ssh ${SSH_OPTIONS[*]}"
    if [[ -z $config ]]; then
        printf '%s' "$base"
    elif [[ $config != *"'"* ]]; then
        printf "%s -F '%s'" "$base" "$config"
    elif [[ $config != *'"'* ]]; then
        printf '%s -F "%s"' "$base" "$config"
    else
        echo "SSH config path contains both ' and \": $config" >&2
        return 1
    fi
}

# Connect with the SSH settings that Mnemosynce manages (keys and known_hosts in
# its data volume), as the sync step and the connection test do. Without them
# ssh falls back to /root/.ssh, which knows none of the hosts trusted in the web
# UI. BackupTask passes the configured path in MNEMOSYNCE_SSH_CONFIG; the
# default is for running the script by hand in the Docker image.
SSH_CONFIG=${MNEMOSYNCE_SSH_CONFIG:-/data/ssh/ssh_config}
[[ -f "$SSH_CONFIG" ]] || SSH_CONFIG=""
ssh_command=$(rsync_ssh_command "$SSH_CONFIG") || exit 1
RSYNC_SSH=(-e "$ssh_command")

log() {
    echo "$(date +%Y-%m-%d\ %H:%M:%S) : $*" >> "$FILE_LOG"
}

# A snapshot is written to a folder of its own and gets its date only when rsync
# completed, so a dated folder is always a complete snapshot:
#   .in-progress-<date>  the backup being written; removed when it fails, and by
#                        the next backup when it was stopped; also a snapshot
#                        that retention is removing
#   .replaced-<date>     the day's previous snapshot, for the moment the new one
#                        takes its name
# Retention and the sync only look at dated folders.
IN_PROGRESS=".in-progress-"
REPLACED=".replaced-"

# Asked to stop (SIGTERM, from the web UI's Stop): rsync and the other programs
# end, and this script removes the incomplete backup and ends too. Parts that
# must not be cut short ignore the signal, as do the programs started there.
stopped=""
trap 'stopped=1' TERM

# Removes a folder. A folder in it without write permission gets it first, as rm
# cannot empty it when Mnemosynce does not run as root. Only folders: a file can
# be shared with other snapshots, its permissions too.
discard() {  # <folder>
    rm -rf -- "$1" 2>/dev/null && return
    find "$1" -type d ! -perm -700 -exec chmod u+rwx {} \;
    rm -rf -- "$1"
}

# A source without files, while the newest snapshot has them, is most likely a
# drive that is not mounted: no snapshot is made of it, and the script ends with
# this code (backup_task.EMPTY_SOURCE), unless MNEMOSYNCE_EMPTY_SOURCE is "accept"
EXIT_EMPTY_SOURCE=3

# Whether a snapshot has a file, or anything else that is not a folder: the
# folders alone can be mount points. The dumps that Mnemosynce itself wrote in
# the source just before (their paths there in MNEMOSYNCE_DUMP, a line each) do
# not count, as they are also written under a mount point.
holds_files() {  # <snapshot>
    local dump found
    local -a files=(! -type d)
    while IFS= read -r dump; do
        [[ -z "$dump" ]] || files+=(! -path "./$dump")
    done < <(printf '%s\n' "${MNEMOSYNCE_DUMP:-}" | sed 's/[][*?\\]/\\&/g')
    found=$(cd -- "$1" && find . "${files[@]}" -print -quit) || true
    [[ -n "$found" ]]
}

DIR_WORK=""
LOCK_FILE=""
FILE_ERRORS=""
on_exit() {
    trap '' TERM
    [[ -z "$FILE_ERRORS" ]] || rm -f -- "$FILE_ERRORS"
    if [[ -n "$FILE_LOG_RUN" && -f "$FILE_LOG_RUN" ]]; then
        cat -- "$FILE_LOG_RUN" >> "${DIR_SNAPSHOT}/backup.log" || true
    fi
    # Not there any more once the backup is complete and has its date
    if [[ -n "$DIR_WORK" && -d "$DIR_WORK" ]]; then
        discard "$DIR_WORK"
    fi
    [[ -z "$LOCK_FILE" ]] || rm -f -- "$LOCK_FILE"
}

# The snapshot of <day> is about to be replaced: the version on the remote store
# is no longer the same, so the sync must send it again, also when it only runs
# after a newer snapshot was made.
forget_synced() {  # <day>
    local file="${DIR_SNAPSHOT}/synced_remote.lst"
    [[ -f "$file" ]] || return 0
    awk -v day="$1" '$0 != day' "$file" > "${file}.tmp"
    mv -- "${file}.tmp" "$file"
}

# Removes what a backup that was stopped left behind. A .replaced-<date> whose
# date is missing was stopped between the two renames below: it is the day's
# complete snapshot, and gets its name back.
clean_up_stopped_backup() {
    local entry name day
    while IFS= read -r entry; do
        name=$(basename "$entry")
        case $name in
            "$IN_PROGRESS"*)
                log "Removing $name, left by a backup or retention that was stopped"
                discard "$entry"
                ;;
            "$REPLACED"*)
                day=${name#"$REPLACED"}
                if [[ -e "${DIR_SNAPSHOT}/${day}" ]]; then
                    log "Removing $name, replaced by a later backup that day"
                    discard "$entry"
                else
                    log "Restoring $day from $name, left by a backup that was stopped"
                    mv -- "$entry" "${DIR_SNAPSHOT}/${day}"
                fi
                ;;
        esac
    done < <(find "$DIR_SNAPSHOT" -mindepth 1 -maxdepth 1 -type d \
        \( -name "${IN_PROGRESS}*" -o -name "${REPLACED}*" \))
}

create_backup() {
    TODAY=$(date +%Y-%m-%d)

    DIR_SNAPSHOT="${DIR_BACKUP%/}/${NAME_SNAPSHOT}"
    DIR_TODAY="${DIR_SNAPSHOT}/${TODAY}"
    DIR_WORK="${DIR_SNAPSHOT}/${IN_PROGRESS}${TODAY}"
    DIR_OLD="${DIR_SNAPSHOT}/${REPLACED}${TODAY}"
    FILE_LOG="${FILE_LOG_RUN:-${DIR_SNAPSHOT}/backup.log}"
    FILE_EXCLUDES="${DIR_SNAPSHOT}/excludes.lst"

    mkdir -p "$DIR_SNAPSHOT"

    # One backup at a time in this folder. The lock is named after the folder, not
    # after the task: another installation can have a task of the same name, with a
    # store of its own. Not in the folder itself, as a network drive may not lock.
    # BackupTask has a lock too, of another name, which it holds while this runs.
    LOCK_FILE="/tmp/mnemosynce-backup-$(readlink -f -- "$DIR_SNAPSHOT" | sha256sum | cut -c1-16).lock"
    exec 200>"$LOCK_FILE"
    flock -n 200 || {
        echo "Another backup is already running for $NAME_SNAPSHOT" >&2
        exit 1
    }
    trap on_exit EXIT

    # Init log
    echo "===== Backup $NAME_SNAPSHOT $(date) =====" >> "$FILE_LOG"

    # Ensure excludes file exists
    [[ -f "$FILE_EXCLUDES" ]] || touch "$FILE_EXCLUDES"

    clean_up_stopped_backup

    if [[ -e "$DIR_TODAY" && ! -d "$DIR_TODAY" ]]; then
        # A non-directory file is squatting on today's path — refuse to proceed.
        log "ERROR: '${DIR_TODAY}' exists but is not a directory. Remove it manually and retry."
        echo "ERROR: '${DIR_TODAY}' exists but is not a directory. Remove it manually and retry." >&2
        exit 1
    fi

    # The newest snapshot, today's included: unchanged files are hard links to it.
    # It must be an actual directory; non-directory entries with date-like names
    # indicate corruption, so warn and skip them.
    LAST_DAY=""
    while IFS= read -r entry; do
        full_path="${DIR_SNAPSHOT}/${entry}"
        if [[ -d "$full_path" ]]; then
            LAST_DAY="$entry"
        else
            log "WARNING: expected directory but found non-directory '${full_path}', skipping"
            echo "WARNING: '${full_path}' is not a directory — possible corruption. Skipping." >&2
        fi
    done < <(find "$DIR_SNAPSHOT" -mindepth 1 -maxdepth 1 \
        -exec basename {} \; | grep -E '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' | sort)

    LINK_DEST=()
    if [[ -n "$LAST_DAY" ]]; then
        # rsync takes a relative --link-dest from the destination; an absolute
        # path avoids that.
        LINK_DEST=(--link-dest="${DIR_SNAPSHOT}/${LAST_DAY}")
        log "Unchanged files are linked to the snapshot of $LAST_DAY"
    else
        log "No earlier snapshot: a full copy"
    fi

    if [[ -n "$stopped" ]]; then
        log "Stopped before the backup started"
        exit 1
    fi
    mkdir -p "$DIR_WORK"
    log "Starting backup for $TODAY in $(basename "$DIR_WORK")"
    echo "Running rsync from '$DIR_SOURCE' to '$DIR_WORK'" >> "$FILE_LOG"

    FILE_ERRORS=$(mktemp)
    local rc=0
    rsync \
        -az --delete --delete-excluded \
        --numeric-ids \
        --exclude-from="$FILE_EXCLUDES" \
        "${LINK_DEST[@]}" \
        "${RSYNC_SSH[@]}" \
        "$DIR_SOURCE"/ "$DIR_WORK"/ >> "$FILE_LOG" 2> "$FILE_ERRORS" || rc=$?
    cat -- "$FILE_ERRORS" >> "$FILE_LOG" || true
    # Files that were deleted after rsync listed them: a source that is in use.
    # Everything else is there, and they are not in the source any more either.
    if [[ $rc -eq 24 ]]; then
        local gone
        gone="Files and folders that disappeared during the backup, and are not in the snapshot: $(
            grep -c ' has vanished: ' "$FILE_ERRORS" || true)"
        log "$gone"
        echo "$gone" >&2
        rc=0
    fi
    if [[ $rc -ne 0 ]]; then
        # on_exit removes the incomplete backup
        if [[ -n "$stopped" ]]; then
            log "Stopped, removing the incomplete backup; the snapshots stay as they were"
        else
            # For the caller: the first errors, and the last line, rsync's summary.
            # There can be one for each file.
            awk 'NR <= 20 { print; next } { last = $0 } END { if (NR > 20) print last }' \
                "$FILE_ERRORS" >&2
            log "ERROR during rsync (exit code $rc), removing the incomplete backup; the snapshots stay as they were"
        fi
        exit 1
    fi

    # Not to be cut short from here: a search that is cut short finds no files,
    # and between the two renames below the day has no snapshot under its name.
    trap '' TERM

    if [[ "${MNEMOSYNCE_EMPTY_SOURCE:-}" != accept && -n "$LAST_DAY" ]] \
        && ! holds_files "$DIR_WORK" && holds_files "${DIR_SNAPSHOT}/${LAST_DAY}"
    then
        # on_exit removes the empty backup
        log "ERROR: the source has no files, and the snapshot of $LAST_DAY does; the snapshots stay as they were"
        exit "$EXIT_EMPTY_SOURCE"
    fi

    # The backup is complete: it takes the date. A snapshot made earlier today
    # steps aside first, and is removed once the new one has its name.
    if [[ -d "$DIR_TODAY" ]]; then
        forget_synced "$TODAY"
        mv -- "$DIR_TODAY" "$DIR_OLD"
        mv -- "$DIR_WORK" "$DIR_TODAY"
        discard "$DIR_OLD"
        log "Replaced the snapshot of $TODAY made earlier today"
    else
        mv -- "$DIR_WORK" "$DIR_TODAY"
    fi

    log "Backup completed successfully"
}

create_backup
