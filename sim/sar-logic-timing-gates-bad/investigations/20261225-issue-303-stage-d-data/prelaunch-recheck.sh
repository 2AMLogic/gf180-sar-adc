#!/usr/bin/env bash
# Issue #303 Stage D: re-read the current sim image identity, read-only, and
# compare it with the image the §6.2 receipts describe (ami-001472b34c8e75632,
# klt 0.10.0, open_pdks f6eeac7d...). 2am batch-image.md, "Reading the current
# sim image identity": the S3 pointer is advisory, so its ami_id is checked
# against the launch template's default version too.
#
#   bash sim/sar-logic-timing-gates-bad/investigations/20261225-issue-303-stage-d-data/prelaunch-recheck.sh <out.json>
#
# Exit 0 when the image is the one the receipts name, 3 when it is not (stop
# and report: receipts 1 and 2 do not carry over), 1 when it could not be read.
# It reads three objects and writes only <out.json>.
set -u

WT="$(cd "$(dirname "$0")/../../../.." && pwd)"
AMZ="${TWOAM_CHECKOUT:-$HOME/GitHub/2am}"
EXPECT_AMI="ami-001472b34c8e75632"
EXPECT_KLT="0.10.0"
EXPECT_OPEN_PDKS="f6eeac7dad085ffcc829ccfd721f7b4ce39edcf7"

[ $# -eq 1 ] || { echo "usage: $0 <out.json>" >&2; exit 2; }
[ -f "$AMZ/infra/aws/batch-fleet.env" ] || { echo "no 2am checkout at $AMZ" >&2; exit 1; }

set -a
. "$AMZ/infra/aws/batch-fleet.env"
set +a
prefix="$BATCH_IMAGES_PREFIX/$BATCH_LAUNCH_TEMPLATE"
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

aws --profile "$BATCH_SUBMIT_PROFILE" --region "$BATCH_REGION" s3api get-object \
    --bucket "$BATCH_JOB_BUCKET" --key "$prefix/current.json" "$work/current.json" >/dev/null 2>"$work/s3.err" \
    || { echo "cannot read s3://$BATCH_JOB_BUCKET/$prefix/current.json: $(head -c 300 "$work/s3.err")" >&2; exit 1; }
template="$(aws --profile "$BATCH_SUBMIT_PROFILE" --region "$BATCH_REGION" ec2 describe-launch-template-versions \
    --launch-template-name "$BATCH_LAUNCH_TEMPLATE" --versions '$Default' \
    --query 'LaunchTemplateVersions[0].[VersionNumber,LaunchTemplateData.ImageId]' --output text 2>"$work/ec2.err")" \
    || { echo "cannot read the default version of $BATCH_LAUNCH_TEMPLATE: $(head -c 300 "$work/ec2.err")" >&2; exit 1; }

checkout_head="$(git -C "$AMZ" rev-parse HEAD)"
doc_row="$(grep -n '^| 20' "$AMZ/infra/aws/batch-image.md" | sed -n '1p' | sed 's/^[0-9]*://')"

EXPECT_AMI="$EXPECT_AMI" EXPECT_KLT="$EXPECT_KLT" EXPECT_OPEN_PDKS="$EXPECT_OPEN_PDKS" \
python3 - "$work/current.json" "$template" "$checkout_head" "$doc_row" "$1" <<'EOF'
import json, os, subprocess, sys
current_path, template, head, row, out = sys.argv[1:6]
cur = json.load(open(current_path))
ami_id = cur.get("ami_id")
version, image_id = template.split()
tools, pdk = cur.get("tools", {}), cur.get("pdk", {})
same = (
    ami_id == os.environ["EXPECT_AMI"]
    and image_id == os.environ["EXPECT_AMI"]
    and tools.get("klt_build") == os.environ["EXPECT_KLT"]
    and pdk.get("gf180mcu_open_pdks") == os.environ["EXPECT_OPEN_PDKS"]
    and cur.get("region") == "us-east-1"
)
doc = {
    "read_at": subprocess.run(["date", "-u", "+%Y-%m-%dT%H:%M:%SZ"], capture_output=True, text=True).stdout.strip(),
    "purpose": "issue #303 Stage D, plan section 6.2 receipts 1-2: is the sim image still the one they describe",
    "expected": {"ami_id": os.environ["EXPECT_AMI"], "tools.klt_build": os.environ["EXPECT_KLT"],
                 "pdk.gf180mcu_open_pdks": os.environ["EXPECT_OPEN_PDKS"]},
    "verdict": "unchanged" if same else "CHANGED: receipts 1 and 2 do not carry over",
    "s3_pointer": cur,
    "launch_template_default": {"name": os.environ.get("BATCH_LAUNCH_TEMPLATE"), "version": int(version), "image_id": image_id},
    "published_table": {"checkout_head": head, "file": "infra/aws/batch-image.md", "newest_row": row},
    "client_klt_version": subprocess.run(["klt", "--version"], capture_output=True, text=True).stdout.strip(),
}
with open(out, "w") as f:
    json.dump(doc, f, indent=2, sort_keys=True)
    f.write("\n")
print(doc["verdict"])
sys.exit(0 if same else 3)
EOF
