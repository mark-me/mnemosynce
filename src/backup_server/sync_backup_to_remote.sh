#!/usr/bin/env bash
# Copy a task's snapshots to the remote, one snapshot per rsync run.
#
# Syncing the whole task folder in one run with --hard-links makes rsync keep
# every file of every snapshot in memory on both ends: a home folder of a
# million files with four snapshots exceeded rsync's 1 GB allocation limit on
# a Raspberry Pi. Each snapshot is therefore sent on its own, with --link-dest
# to the snapshot before it on the remote, so unchanged files become hard links
# there just as they are locally, and memory use no longer grows with the
# number of snapshots.
set -uo pipefail

if [[ $# -lt 3 || $# -gt 4 ]]; then
    echo "Usage: $0 <name> <backup_dir> <remote_dir> [log_file]" >&2
    exit 1
fi

NAME_SNAPSHOT=$1
DIR_REMOTE_ROOT="${3%/}"
DIR_TASK="${2%/}/${NAME_SNAPSHOT}"
DIR_TASK_REMOTE="${DIR_REMOTE_ROOT}/${NAME_SNAPSHOT}"
# Next to the other step logs, where the report email looks for it
FILE_LOG="${4:-${DIR_TASK}/${NAME_SNAPSHOT}_sync_remote.log}"
# Snapshots that were copied to the remote completely: a first line naming the
# destination, then one snapshot name per line
FILE_SYNCED="${DIR_TASK}/synced_remote.lst"
SYNCED_HEADER="# destination: ${DIR_TASK_REMOTE}"
SNAPSHOT_GLOB='[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
SNAPSHOT_RE='^[0-9]{4}-[0-9]{2}-[0-9]{2}$'

# rsync splits the -e command on spaces, but keeps a single- or double-quoted
# part together (it does not understand backslashes). Quote the config path so
# a path with spaces reaches ssh as one -F argument.
rsync_ssh_command() {
    local config=$1
    if [[ $config != *"'"* ]]; then
        printf "ssh -F '%s'" "$config"
    elif [[ $config != *'"'* ]]; then
        printf 'ssh -F "%s"' "$config"
    else
        echo "SSH config path contains both ' and \": $config" >&2
        return 1
    fi
}

# BackupTask passes the SSH config the web UI manages in MNEMOSYNCE_SSH_CONFIG;
# the default is for running the script by hand in the Docker image.
SSH_CONFIG=${MNEMOSYNCE_SSH_CONFIG:-/data/ssh/ssh_config}
RSYNC_SSH=()
if [[ -f "$SSH_CONFIG" ]]; then
    ssh_command=$(rsync_ssh_command "$SSH_CONFIG") || exit 1
    RSYNC_SSH=(-e "$ssh_command")
fi

log() { printf '%s\n' "$*" >> "$FILE_LOG"; }

remote_rsync() { rsync "${RSYNC_SSH[@]}" --log-file="$FILE_LOG" "$@"; }

# Progress for the web app's progress view, when it asks for it: a small file,
# rewritten whole (write, then rename) so a reader never sees half of it.
PROGRESS_FILE=${MNEMOSYNCE_PROGRESS_FILE:-}
PROGRESS_TASK=${MNEMOSYNCE_TASK:-$NAME_SNAPSHOT}
progress_total=0
progress_done=0     # sent completely
progress_failed=0   # whose transfer failed
progress_warned=""
# Never fails: the progress view is a nicety, the sync goes on without it. The
# first failure to write is noted in the sync log.
write_progress() {  # <snapshot> <files> <bytes>
    [[ -n "$PROGRESS_FILE" ]] || return 0
    if ! {
        printf 'task=%s\nsnapshots_total=%s\nsnapshots_done=%s\nsnapshots_failed=%s\n' \
            "$PROGRESS_TASK" "$progress_total" "$progress_done" "$progress_failed"
        printf 'snapshot=%s\nfiles=%s\nbytes=%s\n' "$1" "${2:-0}" "${3:-0}"
    } > "${PROGRESS_FILE}.tmp" 2>/dev/null || ! mv -f "${PROGRESS_FILE}.tmp" "$PROGRESS_FILE" 2>/dev/null; then
        if [[ -z "$progress_warned" ]]; then
            log "Cannot write the progress file $PROGRESS_FILE; the sync goes on without it"
            progress_warned=1
        fi
    fi
    return 0
}

# Read rsync's --info=progress2 output for <snapshot> and pass the number of
# files and bytes sent so far to write_progress, at most once a second. The
# lines end in a carriage return; a line looks like
#   1234567B  45%  12345678B/s  0:01:23 (xfr#123, ir-chk=1000/5000)
# (some rsync versions print the bytes without the B, or with separators).
# Always succeeds, so that in a pipeline only rsync's exit status counts.
track_progress() {  # <snapshot>
    local line bytes="" files=0 last=-1
    while IFS= read -r -d $'\r' line || [[ -n "$line" ]]; do
        line=${line##*$'\n'}
        [[ "$line" =~ ^[[:space:]]*([0-9][0-9,.]*) ]] || continue
        bytes=${BASH_REMATCH[1]//[,.]/}
        if [[ "$line" =~ xfr\#([0-9]+) ]]; then
            files=${BASH_REMATCH[1]}
        fi
        if (( SECONDS != last )); then
            write_progress "$1" "$files" "$bytes"
            last=$SECONDS
        fi
    done
    [[ -n "$bytes" ]] && write_progress "$1" "$files" "$bytes"
    return 0
}

# Send one snapshot: rsync <args...> <source> <destination>. With a progress
# file, rsync also reports its progress, which track_progress reads.
sync_snapshot() {  # <snapshot> <rsync args...>
    local snapshot=$1
    shift
    if [[ -n "$PROGRESS_FILE" ]]; then
        remote_rsync "$@" --info=progress2 --no-human-readable --outbuf=N | track_progress "$snapshot"
    else
        remote_rsync "$@"
    fi
}

contains() { grep -qxF -- "$2" <<< "$1"; }

if [[ ! -d "$DIR_TASK" ]]; then
    echo "No backups found in $DIR_TASK" >&2
    exit 1
fi

echo "===== Sync $NAME_SNAPSHOT to $DIR_TASK_REMOTE $(date) =====" > "$FILE_LOG"

# 1. The task folder without its snapshots (logs, excludes), which also creates
#    it on the remote. The excluded snapshots are protected from --delete. So is
#    a backup that is not complete (.in-progress-<date>, or .replaced-<date>
#    while a second backup on a day takes its name): it is never sent.
if ! remote_rsync -azh --numeric-ids --delete --exclude="/*/${SNAPSHOT_GLOB}/" \
    --exclude="/*/.in-progress-*/" --exclude="/*/.replaced-*/" \
    "$DIR_TASK" "${DIR_REMOTE_ROOT}/"; then
    echo "Cannot sync the task folder to $DIR_TASK_REMOTE" >&2
    exit 1
fi

local_snapshots=$(
    shopt -s nullglob
    for dir in "$DIR_TASK"/$SNAPSHOT_GLOB/; do
        basename "$dir"
    done | LC_ALL=C sort
)
if ! remote_listing=$(rsync "${RSYNC_SSH[@]}" --list-only "${DIR_TASK_REMOTE}/"); then
    echo "Cannot list the snapshots in $DIR_TASK_REMOTE" >&2
    exit 1
fi
remote_snapshots=$(awk '$1 ~ /^d/ { print $NF }' <<< "$remote_listing" | { grep -E "$SNAPSHOT_RE" || true; })
# The list only holds for the destination it was written for: after a change
# of destination every snapshot is checked again, even if a folder of the same
# name happens to exist there.
synced=""
if [[ -f "$FILE_SYNCED" ]]; then
    if [[ "$(head -n 1 "$FILE_SYNCED")" == "$SYNCED_HEADER" ]]; then
        synced=$(tail -n +2 "$FILE_SYNCED")
    else
        log "The remote destination changed since the last sync; sending every snapshot"
    fi
fi
newest=$(tail -n 1 <<< "$local_snapshots")

# 2. Each snapshot, oldest first. Snapshots do not change once a newer one
#    exists, so one that is already complete on the remote is skipped; the
#    newest is always synced, as a second run on the same day updates it.
already_complete() {  # <snapshot>
    [[ "$1" != "$newest" ]] && contains "$synced" "$1" && contains "$remote_snapshots" "$1"
}

# How many snapshots this run sends, known before the first one goes
while read -r snapshot; do
    [[ -n "$snapshot" ]] || continue
    already_complete "$snapshot" || progress_total=$((progress_total + 1))
done <<< "$local_snapshots"
log "Snapshots to send: $progress_total"
write_progress "" 0 0

status=0
previous=""
now_synced=""
while read -r snapshot; do
    [[ -n "$snapshot" ]] || continue
    if already_complete "$snapshot"; then
        log "Snapshot $snapshot is already on the remote"
        now_synced+="$snapshot"$'\n'
        previous=$snapshot
        continue
    fi

    args=(-azh --numeric-ids --ignore-errors --delete)
    if [[ -n "$previous" ]]; then
        # Relative to the destination folder of this snapshot
        args+=(--link-dest="../${previous}")
    fi
    log "Syncing snapshot $snapshot${previous:+ (unchanged files linked to $previous)}"
    write_progress "$snapshot" 0 0
    if sync_snapshot "$snapshot" "${args[@]}" "${DIR_TASK}/${snapshot}/" "${DIR_TASK_REMOTE}/${snapshot}/"; then
        now_synced+="$snapshot"$'\n'
        previous=$snapshot
        progress_done=$((progress_done + 1))
        write_progress "" 0 0
    else
        rc=$?
        echo "Syncing snapshot $snapshot failed (rsync exit code $rc)" >&2
        log "Syncing snapshot $snapshot failed (rsync exit code $rc)"
        status=$rc
        # previous stays the last snapshot known to be complete on the remote:
        # a snapshot whose transfer failed may be partly updated, and files in
        # it must not be taken as unchanged by the next snapshot's --link-dest.
        progress_failed=$((progress_failed + 1))
        write_progress "" 0 0
    fi
done <<< "$local_snapshots"

printf '%s\n%s' "$SYNCED_HEADER" "$now_synced" > "$FILE_SYNCED"

# 3. Snapshots that retention removed locally are removed on the remote too, but
#    only when everything else succeeded. Syncing an empty folder with only that
#    snapshot included deletes it, and works for local and SSH destinations alike.
# The removal syncs from an empty folder: without one (mktemp failed) the
# source would become "/", so the removal is skipped and the step fails.
if [[ $status -eq 0 ]]; then
    if ! empty=$(mktemp -d) || [[ -z "$empty" || ! -d "$empty" ]]; then
        echo "Cannot create a temporary folder; not removing snapshots from the remote" >&2
        log "Cannot create a temporary folder; not removing snapshots from the remote"
        status=1
    fi
fi
if [[ $status -eq 0 ]]; then
    trap 'rmdir "$empty"' EXIT
    while read -r snapshot; do
        [[ -n "$snapshot" ]] || continue
        if ! contains "$local_snapshots" "$snapshot"; then
            log "Removing snapshot $snapshot from the remote"
            if ! remote_rsync -r --delete --include="/${snapshot}/***" --exclude='*' \
                "${empty}/" "${DIR_TASK_REMOTE}/"; then
                echo "Removing snapshot $snapshot from the remote failed" >&2
                status=1
            fi
        fi
    done <<< "$remote_snapshots"
fi

log "===== Sync finished with status $status $(date) ====="
exit "$status"
