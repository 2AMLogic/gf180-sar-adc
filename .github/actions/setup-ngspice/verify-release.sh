#!/usr/bin/env bash
# Verify an upstream ngspice release tarball against its recorded SHA-256.
#
#   verify-release.sh <version>            print the recorded SHA-256
#   verify-release.sh <version> <tarball>  check <tarball> against it
#
# The digests are SHA256SUMS beside this script, in `sha256sum`'s own format
# (`<digest>  ngspice-<version>.tar.gz`); see docs/environment-setup.md §1 for
# where each one comes from and how to add the next. A version with no line
# there fails naming the version, and a tarball whose bytes differ fails
# naming both digests -- either way nothing is extracted or built from it.
# Errors go to stderr: stdout carries only the result, which the action
# captures with $(...), and would otherwise swallow the message.
set -euo pipefail

sums="$(cd "$(dirname "$0")" && pwd)/SHA256SUMS"
version="${1:?usage: verify-release.sh <version> [tarball]}"
tarball="${2:-}"

expected=""
while read -r digest name; do
  if [[ "${name}" == "ngspice-${version}.tar.gz" ]]; then
    expected="${digest}"
    break
  fi
done < "${sums}"

if [[ -z "${expected}" ]]; then
  echo "::error::no SHA-256 is recorded for the ngspice ${version} release tarball. Add a line for ngspice-${version}.tar.gz to .github/actions/setup-ngspice/SHA256SUMS (docs/environment-setup.md §1) before building it." >&2
  exit 1
fi

if [[ -z "${tarball}" ]]; then
  echo "${expected}"
  exit 0
fi

actual="$(sha256sum "${tarball}" | cut -d' ' -f1)"
if [[ "${actual}" != "${expected}" ]]; then
  echo "::error::SHA-256 mismatch for the ngspice ${version} release tarball ${tarball}: recorded ${expected}, downloaded ${actual}" >&2
  exit 1
fi
echo "ngspice-${version}.tar.gz: SHA-256 OK (${expected})"
