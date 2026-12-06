#!/bin/bash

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
ssh_command=$(rsync_ssh_command "$SSH_CONFIG") || exit 1

NAME_SNAPSHOT=$1
DIR_LOCAL=$2/$1
DIR_REMOTE=$3
FILE_LOG=${NAME_SNAPSHOT}_sync_remote.log

printf "Log of step 3: Synching backups - " + $NAME_SNAPSHOT + ' - ' > $FILE_LOG
date >> $FILE_LOG

rsync -azhtH --numeric-ids --ignore-errors --delete --log-file=$FILE_LOG \
  -e "$ssh_command" "${DIR_LOCAL}" "${DIR_REMOTE}"
