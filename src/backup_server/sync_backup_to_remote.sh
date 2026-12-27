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
# Snapshots that this local store copied to the remote completely: a first line
# naming the destination, then one snapshot name per line. Only these are ever
# removed from the remote, so one that retention removed stays on the list until
# it is gone there too. The list is not sent: copied back to a new local store
# with only some of its snapshots, it would have the others removed.
FILE_SYNCED="${DIR_TASK}/synced_remote.lst"
# The pinned snapshots (pins.py): sent on their own, together with the pins of
# snapshots that another store sent
FILE_PINS="pins.json"
PINS="$(dirname -- "$0")/pins.py"
SYNCED_HEADER="# destination: ${DIR_TASK_REMOTE}"
SNAPSHOT_GLOB='[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'
SNAPSHOT_RE='^[0-9]{4}-[0-9]{2}-[0-9]{2}$'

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

# BackupTask passes the SSH config the web UI manages in MNEMOSYNCE_SSH_CONFIG;
# the default is for running the script by hand in the Docker image.
SSH_CONFIG=${MNEMOSYNCE_SSH_CONFIG:-/data/ssh/ssh_config}
[[ -f "$SSH_CONFIG" ]] || SSH_CONFIG=""
ssh_command=$(rsync_ssh_command "$SSH_CONFIG") || exit 1
RSYNC_SSH=(-e "$ssh_command")

log() { printf '%s\n' "$*" >> "$FILE_LOG"; }

# Asked to stop (SIGTERM, from the web UI's Stop): rsync and ssh end, and this
# script ends too, before it takes the next step. A snapshot that did not arrive
# completely keeps its .in-progress- name on the remote.
stopped=""
trap 'stopped=1' TERM
end_when_stopped() {
    [[ -n "$stopped" ]] || return 0
    echo "The sync was stopped" >&2
    log "===== Sync stopped $(date) ====="
    exit 1
}

# A snapshot is sent to .in-progress-<date> on the remote and renamed to the date
# only when it arrived completely, as backup.sh does locally; a snapshot that was
# there already steps aside as .replaced-<date> for that moment. The renames are
# shell commands on the remote store, which the engine already uses there (it
# checks and creates the remote folder over SSH before the sync).
IN_PROGRESS=".in-progress-"
REPLACED=".replaced-"

# Quotes a value for a POSIX shell: the remote login shell parses the command.
shell_quote() {
    local quote="'" escaped="'\\''"
    printf "'%s'" "${1//$quote/$escaped}"
}

# Runs a POSIX sh script with arguments in the task folder on the remote store:
# over SSH for user@host:/path, in a local shell for a local destination.
REMOTE_TARGET=""
REMOTE_PATH=$DIR_TASK_REMOTE
if [[ "$DIR_TASK_REMOTE" =~ ^([^/:]+):(.*)$ ]]; then
    REMOTE_TARGET=${BASH_REMATCH[1]}
    # Without the ~ of the home folder, where a login starts: it is quoted below
    REMOTE_PATH=${BASH_REMATCH[2]#"~/"}
fi
REMOTE_SSH=(ssh "${SSH_OPTIONS[@]}")
if [[ -n "$SSH_CONFIG" ]]; then
    REMOTE_SSH=(ssh -F "$SSH_CONFIG" "${SSH_OPTIONS[@]}")
fi
remote_sh() {  # <script> <args...>
    local script=$1 command="sh -s --" arg
    shift
    if [[ -z "$REMOTE_TARGET" ]]; then
        sh -s -- "$REMOTE_PATH" "$@" <<< "$script"
        return
    fi
    for arg in "$REMOTE_PATH" "$@"; do
        command+=" $(shell_quote "$arg")"
    done
    "${REMOTE_SSH[@]}" "$REMOTE_TARGET" "$command" <<< "$script"
}

# For the scripts below: removes a folder. A folder in it without write permission
# gets it first, as rm cannot empty it when the remote user is not root. Only
# folders: a file can be shared with other snapshots, its permissions too.
DISCARD='
discard() {
    rm -rf -- "$1" 2>/dev/null && return
    find "$1" -type d ! -perm -700 -exec chmod u+rwx {} \;
    rm -rf -- "$1"
}
'

# Removes what a sync that was stopped left on the remote store. A
# .replaced-<date> whose date is missing was stopped between the two renames:
# it is the complete snapshot of that day, and gets its name back.
CLEAN_UP_REMOTE=$DISCARD'
cd "$1" || exit 1
for d in .in-progress-*; do
    [ -d "$d" ] || continue
    echo "Removing $d, left by a sync that was stopped"
    discard "$d" || exit 1
done
for d in .replaced-*; do
    [ -d "$d" ] || continue
    day=${d#.replaced-}
    if [ -e "$day" ]; then
        echo "Removing $d, replaced by a later sync"
        discard "$d" || exit 1
    else
        echo "Restoring $day from $d, left by a sync that was stopped"
        mv -- "$d" "$day" || exit 1
    fi
done
'

# Gives the snapshot that arrived completely its date, replacing the one that
# was there.
COMPLETE_REMOTE=$DISCARD'
cd "$1" || exit 1
s=$2
if [ -d "$s" ]; then
    mv -- "$s" ".replaced-$s" && mv -- ".in-progress-$s" "$s" && discard ".replaced-$s"
else
    mv -- ".in-progress-$s" "$s"
fi
'

# Removes a snapshot. It loses its date first: when the removal is cut short, what
# is left does not look like a whole snapshot, and the next sync removes it.
REMOVE_REMOTE=$DISCARD'
cd "$1" || exit 1
s=$2
[ -d "$s" ] || exit 0
mv -- "$s" ".in-progress-$s" && discard ".in-progress-$s"
'

# The most the sync may send per second, as rsync's --bwlimit takes it (500K,
# 5M), so an upload does not fill the line; BackupTask passes the task's
# sync_bandwidth_limit. Empty: no limit.
BWLIMIT=${MNEMOSYNCE_SYNC_BWLIMIT:-}
RSYNC_LIMIT=()
[[ -n "$BWLIMIT" ]] && RSYNC_LIMIT=(--bwlimit="$BWLIMIT")

remote_rsync() { rsync "${RSYNC_SSH[@]}" "${RSYNC_LIMIT[@]}" --log-file="$FILE_LOG" "$@"; }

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
write_progress() {  # <snapshot> <files> <bytes> [<bytes per second>]
    [[ -n "$PROGRESS_FILE" ]] || return 0
    if ! {
        printf 'task=%s\nsnapshots_total=%s\nsnapshots_done=%s\nsnapshots_failed=%s\n' \
            "$PROGRESS_TASK" "$progress_total" "$progress_done" "$progress_failed"
        printf 'snapshot=%s\nfiles=%s\nbytes=%s\nspeed=%s\nbwlimit=%s\n' \
            "$1" "${2:-0}" "${3:-0}" "${4:-0}" "$BWLIMIT"
    } > "${PROGRESS_FILE}.tmp" 2>/dev/null || ! mv -f "${PROGRESS_FILE}.tmp" "$PROGRESS_FILE" 2>/dev/null; then
        if [[ -z "$progress_warned" ]]; then
            log "Cannot write the progress file $PROGRESS_FILE; the sync goes on without it"
            progress_warned=1
        fi
    fi
    return 0
}

# Read rsync's --info=progress2 output for <snapshot> and pass the number of
# files and bytes sent so far, and the speed, to write_progress, at most once a
# second. The
# lines end in a carriage return; a line looks like
#   1234567B  45%  12345678B/s  0:01:23 (xfr#123, ir-chk=1000/5000)
# (some rsync versions print the bytes without the B, or with separators).
# Always succeeds, so that in a pipeline only rsync's exit status counts.
track_progress() {  # <snapshot>
    local line bytes="" files=0 speed=0 last=-1
    while IFS= read -r -d $'\r' line || [[ -n "$line" ]]; do
        line=${line##*$'\n'}
        [[ "$line" =~ ^[[:space:]]*([0-9][0-9,.]*) ]] || continue
        bytes=${BASH_REMATCH[1]//[,.]/}
        if [[ "$line" =~ xfr\#([0-9]+) ]]; then
            files=${BASH_REMATCH[1]}
        fi
        # The speed in bytes per second, as 1092752B/s, with separators
        # (1,092,752B/s) or with two decimals (1092752.00B/s): groups of
        # thousands have three digits, so two after the last mark are decimals
        if [[ "$line" =~ [[:space:]]([0-9][0-9,.]*)B?/s ]]; then
            speed=${BASH_REMATCH[1]}
            [[ "$speed" =~ [.,][0-9]{2}$ ]] && speed=${speed:0:-3}
            speed=${speed//[,.]/}
        fi
        if (( SECONDS != last )); then
            write_progress "$1" "$files" "$bytes" "$speed"
            last=$SECONDS
        fi
    done
    [[ -n "$bytes" ]] && write_progress "$1" "$files" "$bytes" "$speed"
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

# Whether <lines> has the line <line>. Without another program: one that is ended
# by a stop would say no, and a snapshot that is there would count as gone.
contains() {  # <lines> <line>
    [[ $'\n'"$1"$'\n' == *$'\n'"$2"$'\n'* ]]
}

if [[ ! -d "$DIR_TASK" ]]; then
    echo "No backups found in $DIR_TASK" >&2
    exit 1
fi

echo "===== Sync $NAME_SNAPSHOT to $DIR_TASK_REMOTE $(date) =====" > "$FILE_LOG"

# 1. The task folder without its snapshots (logs, excludes), which also creates
#    it on the remote. The excluded snapshots are protected from --delete. So is
#    a backup that is not complete (.in-progress-<date>, or .replaced-<date>
#    while a second backup on a day takes its name): it is never sent. The list
#    of sent snapshots is hidden, which also removes the copy that earlier
#    versions sent. The pins there stay as they are until step 2.
if ! remote_rsync -azh --numeric-ids --delete --exclude="/*/${SNAPSHOT_GLOB}/" \
    --exclude="/*/.in-progress-*/" --exclude="/*/.replaced-*/" \
    --filter="hide /*/${FILE_SYNCED##*/}" --exclude="/*/${FILE_PINS}" \
    "$DIR_TASK" "${DIR_REMOTE_ROOT}/"; then
    end_when_stopped
    echo "Cannot sync the task folder to $DIR_TASK_REMOTE" >&2
    exit 1
fi

# What a stopped sync left is removed before the snapshots on the remote are
# listed: a snapshot it had set aside gets its name back first.
if ! remote_sh "$CLEAN_UP_REMOTE" >> "$FILE_LOG" 2>&1; then
    end_when_stopped
    echo "Cannot clean up what a stopped sync left in $DIR_TASK_REMOTE" >&2
    log "Cannot clean up what a stopped sync left in $DIR_TASK_REMOTE"
    exit 1
fi

if ! local_snapshots=$(
    shopt -s nullglob
    for dir in "$DIR_TASK"/$SNAPSHOT_GLOB/; do
        basename "$dir"
    done | LC_ALL=C sort
); then
    end_when_stopped
    echo "Cannot list the snapshots in $DIR_TASK" >&2
    exit 1
fi
if ! remote_listing=$(rsync "${RSYNC_SSH[@]}" --list-only "${DIR_TASK_REMOTE}/"); then
    end_when_stopped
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
newest=${local_snapshots##*$'\n'}
end_when_stopped

# 2. The pins. A store that never had one leaves those on the remote alone, and
#    the pin of a snapshot that only the remote has, sent by another store, is
#    kept there: this may be a new store, and that the only copy.
send_pins() {
    [[ -f "${DIR_TASK}/${FILE_PINS}" ]] || return 0
    local theirs merged snapshot sent=0
    local -a others=()
    theirs=$(remote_sh 'cd "$1" || exit 1; [ ! -f "$2" ] || cat -- "$2"' "$FILE_PINS") || return 1
    while read -r snapshot; do
        [[ -n "$snapshot" ]] || continue
        contains "$local_snapshots" "$snapshot" || contains "$synced" "$snapshot" \
            || others+=("$snapshot")
    done <<< "$remote_snapshots"
    merged=$(mktemp) || return 1
    printf '%s' "$theirs" | python3 -I "$PINS" merge "$DIR_TASK" "${others[@]}" > "$merged" \
        && chmod 644 -- "$merged" \
        && remote_rsync -ptz "$merged" "${DIR_TASK_REMOTE}/${FILE_PINS}" || sent=1
    rm -f -- "$merged"
    return "$sent"
}
if ! send_pins; then
    end_when_stopped
    echo "Cannot send which snapshots are pinned to $DIR_TASK_REMOTE" >&2
    log "Cannot send which snapshots are pinned to $DIR_TASK_REMOTE"
    exit 1
fi

# 3. Each snapshot, oldest first. Snapshots do not change once a newer one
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
    [[ -z "$stopped" ]] || break
    if already_complete "$snapshot"; then
        log "Snapshot $snapshot is already on the remote"
        now_synced+="$snapshot"$'\n'
        previous=$snapshot
        continue
    fi

    # Sent to a folder of its own; unchanged files are hard links, relative to
    # that folder, to the version of this snapshot already on the remote (a
    # second backup on a day) and to the snapshot before it.
    args=(-azh --numeric-ids --ignore-errors --delete)
    if contains "$remote_snapshots" "$snapshot"; then
        args+=(--link-dest="../${snapshot}")
    fi
    if [[ -n "$previous" ]]; then
        args+=(--link-dest="../${previous}")
    fi
    log "Syncing snapshot $snapshot${previous:+ (unchanged files linked to $previous)}"
    write_progress "$snapshot" 0 0
    rc=0
    sync_snapshot "$snapshot" "${args[@]}" "${DIR_TASK}/${snapshot}/" \
        "${DIR_TASK_REMOTE}/${IN_PROGRESS}${snapshot}/" || rc=$?
    if [[ $rc -eq 0 ]]; then
        # Not to be cut short: in between, a snapshot that is sent again has no
        # version under its name
        trap '' TERM
        if ! remote_sh "$COMPLETE_REMOTE" "$snapshot" >> "$FILE_LOG" 2>&1; then
            echo "Cannot give snapshot $snapshot its name on the remote" >&2
            log "Cannot give snapshot $snapshot its name on the remote"
            rc=1
        fi
        trap 'stopped=1' TERM
    fi
    if [[ $rc -eq 0 ]]; then
        now_synced+="$snapshot"$'\n'
        previous=$snapshot
        progress_done=$((progress_done + 1))
        write_progress "" 0 0
    elif [[ -n "$stopped" ]]; then
        log "Stopped while sending snapshot $snapshot; the next sync sends it"
        break
    else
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

if [[ -n "$stopped" ]]; then
    # The snapshots it did not get to are on the remote as they were
    while read -r snapshot; do
        [[ -n "$snapshot" ]] || continue
        contains "$now_synced" "$snapshot" || now_synced+="$snapshot"$'\n'
    done <<< "$synced"
fi

# The snapshots on the remote that are no longer in the local store. Only one
# that this store sent was removed by its retention. The others were sent by
# another one: this store is new, or an empty folder because its drive is not
# mounted, and the remote may have the only copy.
to_remove=""
while read -r snapshot; do
    [[ -n "$snapshot" ]] || continue
    contains "$local_snapshots" "$snapshot" && continue
    if contains "$synced" "$snapshot"; then
        to_remove+="$snapshot"$'\n'
    else
        log "Leaving snapshot $snapshot on the remote: this local store did not send it"
    fi
done <<< "$remote_snapshots"

write_synced() {  # <snapshots still to remove>
    local line
    printf '%s\n%s' "$SYNCED_HEADER" "$now_synced" > "$FILE_SYNCED"
    while read -r line; do
        [[ -n "$line" ]] || continue
        contains "$now_synced" "$line" || printf '%s\n' "$line" >> "$FILE_SYNCED"
    done <<< "$1"
}
write_synced "$to_remove"
end_when_stopped

# 4. Snapshots that retention removed locally are removed on the remote too, but
#    only when everything else succeeded.
if [[ $status -eq 0 ]]; then
    not_removed=""
    while read -r snapshot; do
        [[ -n "$snapshot" ]] || continue
        end_when_stopped
        log "Removing snapshot $snapshot from the remote"
        if ! remote_sh "$REMOVE_REMOTE" "$snapshot" >> "$FILE_LOG" 2>&1; then
            end_when_stopped
            echo "Removing snapshot $snapshot from the remote failed" >&2
            not_removed+="$snapshot"$'\n'
            status=1
        fi
    done <<< "$to_remove"
    write_synced "$not_removed"
fi

log "===== Sync finished with status $status $(date) ====="
exit "$status"
