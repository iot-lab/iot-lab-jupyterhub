#!/bin/bash
# Notebooks of the image (/opt/notebooks/<name>, the training notebooks
# mounted by the hub included) in the work volume, run by the entrypoint
# before JupyterLab starts.
#
# - A directory missing from the volume is copied; the copy of the user is
#   never overwritten.
# - A directory that is a git clone has a version: its last tag. When the
#   commit of that tag is not in the history of the copy of the user,
#   NEW-VERSION.md in the copy says so and points to update.md; it is removed
#   once the copy has the commit (update.md fetches it, tags or not).

set -e

WORK=${WORK:-/home/${NB_USER}/work}
NOTICE=NEW-VERSION.md

git_in() {
    git -c safe.directory='*' -C "$@"
}

# Last tag of a git directory, empty without git or tags
notebooks_version() {
    git_in "$1" describe --tags --abbrev=0 2>/dev/null || true
}

# Whether the copy has the commit of the tag of the notebooks of the image
has_version() {
    local commit
    commit=$(git_in "$1" rev-list -n 1 "$3" 2>/dev/null) || return 1
    git_in "$2" merge-base --is-ancestor "${commit}" HEAD 2>/dev/null
}

write_notice() {
    local copy=$1 latest=$2 current=$3
    {
        echo "## New version of the notebooks: ${latest}"
        echo
        echo "Your copy of the notebooks is ${current:-older than ${latest}}."
        echo
        if [ -f "${copy}/update.md" ]
        then
            echo "Open [update.md](update.md) to update it: your current work is"
            echo "kept in a snapshot branch, then you start from a clean ${latest}."
        else
            echo "To start from a clean ${latest}, rename this directory: it is"
            echo "copied again at the next start of the server."
        fi
        echo
        echo "This file is removed at the next start once the copy is up to date."
    } > "${copy}/${NOTICE}"
}

for dir in /opt/notebooks/*/
do
    [ -d "${dir}" ] || continue
    name=$(basename "${dir}")
    copy="${WORK}/${name}"
    if [ ! -d "${copy}" ]
    then
        echo "Copying the ${name} notebooks"
        cp -R "${dir}" "${copy}"
    fi

    latest=$(notebooks_version "${dir}")
    [ -n "${latest}" ] || continue
    if ! has_version "${dir}" "${copy}" "${latest}"
    then
        current=$(notebooks_version "${copy}")
        echo "The ${name} notebooks are ${current:-untagged}, ${latest} is available"
        write_notice "${copy}" "${latest}" "${current}"
    else
        rm -f "${copy}/${NOTICE}"
    fi
done
