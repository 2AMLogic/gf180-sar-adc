#!/usr/bin/env bash
# Offline regression test for launch-stage-d.sh. Nothing is submitted: klt is a
# stand-in that records batch calls, and the claim repository, the pinned PDK
# file, the shared volare root and the provisioner checkout are all fixtures in
# a temporary directory. The script under test is a copy with its claim URL,
# volare root and pinned digest rewritten to the fixtures.
#
#   bash test-launch-stage-d.sh
set -u
SRC="$(cd "$(dirname "$0")" && pwd)"
REL="sim/sar-logic-timing-gates-bad/investigations/20261225-issue-303-stage-d-data"
T="$(mktemp -d)" || exit 1
trap 'rm -rf "${T:?}"' EXIT
export GIT_CONFIG_GLOBAL=/dev/null GIT_CONFIG_NOSYSTEM=1
export GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@invalid GIT_COMMITTER_NAME=t GIT_COMMITTER_EMAIL=t@invalid
fails=0

mkdir -p "$T/bin"
cat > "$T/bin/klt" <<'MOCK'
#!/usr/bin/env bash
[ "$1" = --version ] && { echo "klt 0.10.0"; exit 0; }
echo "$KLT_BATCH_PROVISION_SCRIPT" >> "$CALLS"
MOCK
chmod +x "$T/bin/klt"

# A fresh set of fixtures in $C.
setup() {
    C="$T/$1"
    local pin="$C/home/.ciel/ciel/gf180mcu/versions/f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"
    local digest
    mkdir -p "$pin/gf180mcuD/libs.tech/ngspice" "$C/wt/$REL" "$C/prov"
    echo pinned > "$pin/gf180mcuD/libs.tech/ngspice/design.ngspice"
    digest="$(sha256sum "$pin/gf180mcuD/libs.tech/ngspice/design.ngspice")"
    git init -q --bare "$C/shared.git"
    git init -q --bare "$C/fork.git"
    git init -q "$C/wt"
    git -C "$C/wt" remote add origin "$C/shared.git"
    sed -e "s|^CLAIM_URL=.*|CLAIM_URL=\"$C/shared.git\"|" \
        -e "s|^VOL=.*|VOL=\"$C/volare\"|" \
        -e "s|^DESIGN_SHA=.*|DESIGN_SHA=\"${digest%% *}\"|" \
        "$SRC/launch-stage-d.sh" > "$C/wt/$REL/launch-stage-d.sh"
    cp "$SRC"/*.request.json "$SRC/vdd2-3p63v.spice" "$C/wt/$REL/"
    git init -q "$C/prov"
    printf '#!/bin/sh\n' > "$C/prov/provision.sh"
    chmod +x "$C/prov/provision.sh"
    git -C "$C/prov" add provision.sh
    git -C "$C/prov" commit -qm provisioner
    : > "$C/calls"
}
# launch <run-dir name> [VAR=value...]
launch() {
    local out="$1"; shift
    env HOME="$C/home" PATH="$T/bin:$PATH" CALLS="$C/calls" \
        KLT_BATCH_PROVISION_SCRIPT="$C/prov/provision.sh" "$@" \
        bash "$C/wt/$REL/launch-stage-d.sh" "$C/$out" > "$C/$out.log" 2>&1
}
calls() { wc -l < "$C/calls" | tr -d ' '; }
claimed() { [ -n "$(git -C "$1" for-each-ref refs/claims)" ] && echo yes || echo no; }
check() {
    if [ "$2" = "$3" ]; then echo "ok   $1"; else echo "FAIL $1: got '$2', want '$3'"; fails=1; fi
}
refused() {
    check "$1: exit" "$2" 2
    check "$1: batch calls" "$(calls)" 0
    check "$1: claim released" "$(claimed "$C/shared.git")" no
}

setup ok
launch run; check "submit: exit" $? 0
check "submit: provisioner passed to klt" "$(cat "$C/calls")" "$(realpath "$C/prov/provision.sh")"
check "submit: revision recorded" \
    "$(grep -c "^launcher: $(git -C "$C/prov" rev-parse HEAD) " "$C/run/launch-environment.txt")" 1
launch again; check "second worker: exit" $? 2
check "second worker: batch calls" "$(calls)" 1

setup race
for i in 1 2 3 4 5 6; do launch "run$i" & done
wait
check "six concurrent: batch calls" "$(calls)" 1

# A push URL that differs from the fetch URL must not move the claim.
setup pushurl
git -C "$C/wt" remote set-url --push origin "$C/fork.git"
launch run; check "origin pushurl: exit" $? 0
check "origin pushurl: claim in shared" "$(claimed "$C/shared.git")" yes
check "origin pushurl: fork untouched" "$(claimed "$C/fork.git")" no

for key in insteadOf pushInsteadOf; do
    setup "$key"
    git -C "$C/wt" config "url.$C/fork.git.$key" "$C/shared.git"
    launch run; refused "url rewrite $key" $?
    check "url rewrite $key: fork untouched" "$(claimed "$C/fork.git")" no
done

# A rewrite's destination can carry a credential; the refusal must not print it.
for key in insteadOf pushInsteadOf; do
    setup "secret-$key"
    git -C "$C/wt" config "url.https://user:PLACEHOLDER@example.invalid/.$key" "$C/shared.git"
    launch run; refused "credentialed $key" $?
    check "credentialed $key: kind named" "$(grep -c "url\.<base>\.$key rule" "$C/run.log")" 1
    check "credentialed $key: destination not printed" "$(grep -cE 'PLACEHOLDER|example\.invalid' "$C/run.log")" 0
done

for input in A-save-netlist.request.json B-save-all.request.json vdd2-3p63v.spice; do
    setup "changed-$input"
    echo >> "$C/wt/$REL/$input"
    launch run; refused "changed $input" $?
done

setup urlremote
git -C "$C/wt" config "remote.$C/shared.git.pushurl" "$C/fork.git"
launch run; refused "remote named as the claim URL" $?
check "remote named as the claim URL: fork untouched" "$(claimed "$C/fork.git")" no

setup unset
launch run KLT_BATCH_PROVISION_SCRIPT=; refused "provisioner unset" $?
setup dirty
echo '# edit' >> "$C/prov/provision.sh"
launch run; refused "provisioner modified" $?

# A directory where a log belongs makes that open fail. The run directory must
# not exist at the start, so a mkdir wrapper plants it.
for log in set.stdout.json set.stderr.txt; do
    setup "log-$log"
    real="$(command -v mkdir)"
    mkdir "$C/shim"
    # shellcheck disable=SC2016  # $@ and $a belong to the generated wrapper
    printf '#!/bin/sh\n%s "$@" || exit\nfor a; do [ "$a" != "%s" ] || %s "$a/%s"; done\n' \
        "$real" "$C/run" "$real" "$log" > "$C/shim/mkdir"
    chmod +x "$C/shim/mkdir"
    launch run PATH="$C/shim:$T/bin:$PATH"; refused "unopenable $log" $?
    check "unopenable $log: planted" "$([ -d "$C/run/$log" ] && echo yes || echo no)" yes
    check "unopenable $log: no start marker" "$([ -e "$C/run/launch-started-at.txt" ] && echo yes || echo no)" no
done

[ "$fails" = 0 ] && echo "all checks passed"
exit "$fails"
