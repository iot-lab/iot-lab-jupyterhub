#!/bin/bash
# Test of jupyterlab-minimal/notebooks.sh in the minimal image: copy of the
# notebooks in the work volume, notice of a new version (last git tag).
#
#     tests/notebooks/run.sh [image]
#
# The image defaults to fitiotlab/iot-lab-jupyterlab-minimal.

set -euo pipefail

IMAGE=${1:-fitiotlab/iot-lab-jupyterlab-minimal}
TMP=$(mktemp -d)
trap 'docker run --rm -u 0 -v "${TMP:?}:/t" --entrypoint sh "${IMAGE}" -c "rm -rf /t/*"; rmdir "${TMP:?}"' EXIT

FAILED=0
check() {
    if eval "$2"
    then
        echo "[PASS] $1"
    else
        echo "[FAIL] $1"
        FAILED=1
    fi
}

git_in() {
    git -C "$1" -c user.name=test -c user.email=test@example.org "${@:2}" >/dev/null
}

# The training notebooks: a git clone mounted on /opt/training, linked from
# /opt/notebooks as in the training image; the zephyr notebooks: no git
mkdir -p "${TMP}/training" "${TMP}/notebooks/zephyr" "${TMP}/work"
git_in "${TMP}/training" init -b main
echo "# update" > "${TMP}/training/update.md"
git_in "${TMP}/training" add update.md
git_in "${TMP}/training" commit -m v1
git_in "${TMP}/training" tag v1
echo "# zephyr" > "${TMP}/notebooks/zephyr/getting-started.md"
ln -s /opt/training "${TMP}/notebooks/training"
chmod -R a+rwX "${TMP}"

# Run notebooks.sh as in the entrypoint, or a command in the volume
run() {
    docker run --rm -v "${TMP}/notebooks:/opt/notebooks:ro" -v "${TMP}/training:/opt/training:ro" \
        -v "${TMP}/work:/home/jovyan/work" --entrypoint bash "${IMAGE}" -c "$1"
}

COPY=${TMP}/work/training
NOTICE=${COPY}/NEW-VERSION.md

run /srv/notebooks.sh
check "first start: training copied" '[ -f "${COPY}/update.md" ]'
check "first start: zephyr copied" '[ -f "${TMP}/work/zephyr/getting-started.md" ]'
check "first start: no notice" '[ ! -e "${NOTICE}" ]'

# A commit without tag: no notice, the version is the tag
# Written in the container: the copy belongs to jovyan, not to the user
# running the test (uid 1001 on GitHub)
run "echo '# edited by the user' >> ~/work/training/update.md"
git_in "${TMP}/training" commit --allow-empty -m "after v1"
run /srv/notebooks.sh
check "new commit, no tag: no notice" '[ ! -e "${NOTICE}" ]'
check "the copy of the user is kept" 'grep -q "edited by the user" "${COPY}/update.md"'

# A new tag: notice in the copy, pointing to update.md
git_in "${TMP}/training" tag v2
run /srv/notebooks.sh
check "new tag: notice" 'grep -q "New version of the notebooks: v2" "${NOTICE}"'
check "new tag: current version in the notice" 'grep -q "Your copy of the notebooks is v1" "${NOTICE}"'
check "new tag: points to update.md" 'grep -q "(update.md)" "${NOTICE}"'
check "new tag: the copy of the user is kept" 'grep -q "edited by the user" "${COPY}/update.md"'

# A copy without tags (made before the tags): notice
run "cd ~/work/training && git tag -d v1 >/dev/null && /srv/notebooks.sh"
check "copy without tags: notice" 'grep -q "older than v2" "${NOTICE}"'

# update.md as deployed today: snapshot, then the deployed version, without
# its tags; the copy has the commit of v2
run "cd ~/work/training && git checkout -qb snapshot-test && git -c user.name=t -c user.email=t@t commit -qam snapshot &&
     git -c safe.directory=/opt/training fetch -q /opt/training HEAD && git checkout -q -B main FETCH_HEAD &&
     /srv/notebooks.sh"
check "updated copy: notice removed" '[ ! -e "${NOTICE}" ]'
check "updated copy: the snapshot branch keeps the work of the user" \
    'run "git -C ~/work/training show snapshot-test:update.md" | grep -q "edited by the user"'

# Commits after the tag on the copy (user work on main): still up to date
run "cd ~/work/training && echo work >> update.md && git -c user.name=t -c user.email=t@t commit -qam work && /srv/notebooks.sh"
check "user commits after the tag: no notice" '[ ! -e "${NOTICE}" ]'

# Directories without git: never a notice
check "no git: no notice" '[ ! -e "${TMP}/work/zephyr/NEW-VERSION.md" ]'

exit ${FAILED}
