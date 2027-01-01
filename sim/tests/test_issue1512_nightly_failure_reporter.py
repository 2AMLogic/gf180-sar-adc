"""One job files the nightly failure issues (#1512).

Each test job in `nightly-pdk.yml` ends by composing a report of its own
failure and passes it on as a job output. `report-failures` is the only job
that turns a report into an issue. That path runs on a schedule only, so no
pull request and no `ci:pdk` run reaches it, and a break in it is silent: the
nightly goes red and nobody is told.

These tests hold the wiring in place: the reporter waits for every job, every
report step reaches a job output, and only the reporter can write issues.
Where `node` is installed they also run the workflow's own scripts against a
mock GitHub client.
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
WORKFLOW = REPO / ".github" / "workflows" / "nightly-pdk.yml"
REPORTER = "report-failures"
NODE = shutil.which("node")
# Linux's limit on one "NAME=value" environment string, with its closing NUL.
MAX_ENV_STRING = 128 * 1024
REPORT_OUTPUT = re.compile(r"      ([\w-]+): \$\{\{ steps\.([\w-]+)\.outputs\.report \}\}")

# Runs one github-script `script:` the way the action does, with a mock client.
DRIVER = r"""
// Node 18 and older lack these. The local checks run on whatever `node` is
// installed, so a script that needs them must fail on a newer one too.
delete String.prototype.toWellFormed;
delete String.prototype.isWellFormed;
const input = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const issues = input.open;
const log = { calls: [], notices: [], failed: [], outputs: {}, issues };
let next = 9000;
const hit = (name, params) => {
  log.calls.push([name, params]);
  if (log.calls.length === input.fail_call) throw new Error('mock API error');
};
const listForRepo = () => {};
const github = {
  paginate: async (fn, params) => {
    hit(fn === listForRepo ? 'list' : 'unknown', params);
    return JSON.parse(JSON.stringify(issues));
  },
  rest: { issues: {
    listForRepo,
    create: async (p) => {
      hit('create', p);
      issues.unshift({ number: next, body: p.body, labels: p.labels });
      return { data: { number: next++ } };
    },
    createComment: async (p) => { hit('comment', p); return { data: {} }; },
    addLabels: async (p) => { hit('label', p); return { data: {} }; },
  } },
};
const core = {
  info() {},
  notice: (m) => log.notices.push(m),
  setFailed: (m) => log.failed.push(m),
  setOutput: (k, v) => { log.outputs[k] = v; },
};
const context = {
  serverUrl: 'https://github.com', repo: { owner: 'o', repo: 'r' }, runId: 1, sha: 'abc',
};
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
new AsyncFunction('require', 'github', 'context', 'core', input.script)(require, github, context, core)
  .then(() => console.log(JSON.stringify(log)));
"""


def _jobs():
    """Job id -> its lines. `jobs:` is the workflow's last top-level key."""
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    jobs, current = {}, None
    for line in lines[lines.index("jobs:") + 1:]:
        job = re.fullmatch(r"  ([\w-]+):", line)
        if job:
            current = jobs.setdefault(job.group(1), [])
        elif current is not None:
            current.append(line)
    return jobs


def _yaml(lines):
    """The lines that are YAML keys: no comments, no script or shell text."""
    return [l for l in lines if l.strip() and not l.lstrip().startswith("#")
            and len(l) - len(l.lstrip()) <= 10]


def _scripts(lines):
    """Step id -> the text of its github-script `script:` block."""
    scripts, step_id, body = {}, None, None
    for line in lines:
        if body is not None and (not line.strip() or line.startswith(" " * 12)):
            body.append(line[12:])
            continue
        body = None
        if line.startswith("      - "):
            step_id = None
        elif line.startswith("        id: "):
            step_id = line.split(": ", 1)[1]
        elif line == "          script: |":
            body = []
            scripts[step_id] = body
    return {step: "\n".join(text) for step, text in scripts.items()}


def _report_outputs(lines):
    """Job output name -> id of the step whose report it carries."""
    start = lines.index("    outputs:") + 1
    block = []
    for line in _yaml(lines[start:]):
        if not line.startswith("      "):
            break
        block.append(line)
    matches = [REPORT_OUTPUT.fullmatch(line) for line in block]
    assert all(matches), f"an output is not a report: {block}"
    return {m.group(1): m.group(2) for m in matches}


def _run(script, *, env=None, open_issues=(), fail_call=0):
    request = {"script": script, "open": list(open_issues), "fail_call": fail_call}
    # `env` goes through the real environment, as on the runner, so that a
    # value too large to start a process with fails here too.
    done = subprocess.run([NODE, "-e", DRIVER], input=json.dumps(request),
                          env={**os.environ, **(env or {})},
                          capture_output=True, encoding="utf-8", check=True)
    return json.loads(done.stdout)


def _to_json(needs):
    """`toJSON(needs)` as the Actions runner writes it."""
    text = json.dumps(needs, indent=2, ensure_ascii=False)
    for char in "\x85\u2028\u2029":
        text = text.replace(char, f"\\u{ord(char):04x}")
    return text


class ReporterWiringTests(unittest.TestCase):
    def setUp(self):
        self.jobs = _jobs()
        self.test_jobs = {j: l for j, l in self.jobs.items() if j != REPORTER}

    def test_reporter_waits_for_every_other_job(self):
        # A job left out of `needs:` would fail without an issue being filed.
        needs = [l for l in self.jobs[REPORTER] if l.startswith("    needs: ")]
        self.assertEqual(len(needs), 1)
        listed = re.fullmatch(r"    needs: \[(.+)\]", needs[0]).group(1).split(", ")
        self.assertEqual(sorted(listed), sorted(self.test_jobs))
        self.assertGreaterEqual(len(self.test_jobs), 4)

    def test_only_the_reporter_can_write_issues(self):
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertNotIn("write-all", text)
        before_jobs = text.split("\njobs:\n")[0].splitlines()
        grants = {"(workflow)": before_jobs, **self.jobs}
        for job, lines in grants.items():
            writes = [l.strip() for l in _yaml(lines) if re.fullmatch(r"\s+[\w-]+: write", l)]
            with self.subTest(job=job):
                self.assertEqual(writes, ["issues: write"] if job == REPORTER else [])

    def test_only_the_reporter_calls_the_github_api(self):
        for job, lines in self.test_jobs.items():
            with self.subTest(job=job):
                self.assertFalse([l for l in lines if "github.rest" in l or "github.paginate" in l])

    def test_every_report_step_is_a_job_output(self):
        for job, lines in self.test_jobs.items():
            with self.subTest(job=job):
                composing = {step for step, script in _scripts(lines).items()
                             if "core.setOutput('report'" in script}
                self.assertTrue(composing, "no step composes a failure report")
                self.assertNotIn(None, composing, "a report step has no id")
                # Equal sets: nothing composed is dropped, and the job has no
                # other output for the reporter to mistake for a report.
                self.assertEqual(set(_report_outputs(lines).values()), composing)


@unittest.skipUnless(NODE, "node is not installed")
class ReporterBehaviourTests(unittest.TestCase):
    MARKER = "<!-- a-marker -->"

    @classmethod
    def setUpClass(cls):
        cls.jobs = _jobs()
        cls.reporter = _scripts(cls.jobs[REPORTER])[None]

    def report(self, needs, **kwargs):
        return _run(self.reporter, env={"NEEDS": _to_json(needs)}, **kwargs)

    def compose_all(self, log_text=None):
        """`needs` after every job failed and stage 4 regressed.

        Runs the workflow's own report steps. Every log they read holds
        `log_text`, or is missing when that is None.
        """
        needs = {}
        with tempfile.TemporaryDirectory() as runner_temp:
            env = {"RUNNER_TEMP": runner_temp, "STAGE4_REGRESSED": "true"}
            for job, lines in self.jobs.items():
                if job == REPORTER:
                    continue
                scripts = _scripts(lines)
                if log_text is not None:
                    for log in re.findall(r"RUNNER_TEMP\}/([\w.-]+)", "\n".join(scripts.values())):
                        Path(runner_temp, log).write_text(log_text, encoding="utf-8")
                outputs = {name: _run(scripts[step], env=env)["outputs"]["report"]
                           for name, step in _report_outputs(lines).items()}
                needs[job] = {"result": "failure", "outputs": outputs}
        return needs

    def one_report(self, **fields):
        fields = {"marker": self.MARKER, "what": "a failure", "title": "T",
                  "body": self.MARKER + "\nB", **fields}
        return {"klt-layout": {"result": "failure", "outputs": {"report": json.dumps(fields)}},
                "selftest": {"result": "success", "outputs": {}}}

    def test_files_a_new_issue_when_none_carries_the_marker(self):
        not_a_match = [
            {"number": 1, "body": None, "labels": []},
            {"number": 2, "body": "another marker", "labels": []},
            {"number": 3, "body": self.MARKER, "labels": [], "pull_request": {}},
        ]
        log = self.report(self.one_report(), open_issues=not_a_match)
        self.assertEqual([c[0] for c in log["calls"]], ["list", "create"])
        self.assertEqual(log["calls"][0][1],
                         {"owner": "o", "repo": "r", "state": "open", "per_page": 100})
        self.assertEqual(log["calls"][1][1], {
            "owner": "o", "repo": "r", "title": "T", "body": self.MARKER + "\nB",
            "labels": ["loom:triage"]})
        self.assertEqual(log["notices"], ["a failure filed as #9000"])
        self.assertEqual(log["failed"], [])

    def test_comments_on_the_open_issue_carrying_the_marker(self):
        open_issues = [{"number": 7, "body": "x " + self.MARKER, "labels": []}]
        log = self.report(self.one_report(), open_issues=open_issues)
        self.assertEqual(log["calls"][1:], [
            ["comment", {"owner": "o", "repo": "r", "issue_number": 7,
                         "body": self.MARKER + "\nB"}]])
        self.assertEqual(log["notices"], ["a failure appended to #7"])

    def test_urgent_report_labels_the_issue(self):
        log = self.report(self.one_report(urgent=True))
        self.assertEqual(log["calls"][1][1]["labels"], ["loom:triage", "loom:urgent"])
        for labels, expected in (
            ([{"name": "loom:triage"}], ["list", "comment", "label"]),
            ([{"name": "loom:urgent"}], ["list", "comment"]),
            (["loom:urgent"], ["list", "comment"]),
        ):
            with self.subTest(labels=labels):
                open_issues = [{"number": 7, "body": self.MARKER, "labels": labels}]
                log = self.report(self.one_report(urgent=True), open_issues=open_issues)
                self.assertEqual([c[0] for c in log["calls"]], expected)
        self.assertEqual(log["failed"], [])

    def test_failed_job_without_a_report_is_named(self):
        needs = self.one_report()
        needs["selftest"]["result"] = "failure"
        log = self.report(needs)
        self.assertEqual(log["failed"], ["selftest failed without a report"])
        self.assertEqual(log["notices"], ["a failure filed as #9000"])

    def test_every_job_s_report_is_filed_and_one_error_does_not_stop_the_rest(self):
        # The workflow's own report steps, as on a night when everything failed
        # before any log was written and stage 4 had regressed.
        needs = self.compose_all()
        composed = sum(len(job["outputs"]) for job in needs.values())
        self.assertGreaterEqual(composed, 5)

        first = self.report(needs)
        created = [params for name, params in first["calls"] if name == "create"]
        self.assertEqual(len(created), composed)
        self.assertEqual(first["failed"], [])
        markers = {c["body"].splitlines()[0] for c in created}
        self.assertEqual(len(markers), composed, "two reports share a dedup marker")
        for marker in markers:
            self.assertRegex(marker, r"^<!-- nightly-pdk-[\w-]+ -->$")
        urgent = [c["title"] for c in created if "loom:urgent" in c["labels"]]
        self.assertEqual(urgent, [
            "Nightly PDK check: corner switching is NOT verified (stage 4 regression)"])
        self.assertTrue(all(c["labels"][0] == "loom:triage" for c in created))

        # The next night each report finds its own issue and comments on it.
        second = self.report(needs, open_issues=first["issues"])
        self.assertEqual(sorted({c[0] for c in second["calls"]}), ["comment", "list"])
        commented = [p["issue_number"] for name, p in second["calls"] if name == "comment"]
        self.assertEqual(sorted(commented), [9000 + n for n in range(composed)])

        # An API error while filing the first report leaves the others filed.
        broken = self.report(needs, fail_call=2)
        self.assertEqual(len(broken["failed"]), 1)
        self.assertEqual(len(broken["notices"]), composed - 1)

    # A line every report step picks out of its log.
    PICKED = "ERROR ::error "
    CUT = "(excerpt cut here; see the run log)"

    def test_oversized_logs_do_not_stop_any_report(self):
        # All reports share one environment variable. If it is too large the
        # reporter never starts and nothing is filed, stage 4 included.
        # The cut falls in the middle of an emoji, which must not leave half of it.
        fillers = {"plain": "x", "JSON": '["x","y"],', "control": "\x1b",
                   "next line": "\x85", "emoji": "\U0001f600a"}
        for name, filler in fillers.items():
            with self.subTest(filler=name):
                needs = self.compose_all(self.PICKED + filler * 40000)
                value = f"NEEDS={_to_json(needs)}\0".encode("utf-8")
                self.assertLessEqual(len(value), MAX_ENV_STRING)
                log = self.report(needs)
                created = [params for call, params in log["calls"] if call == "create"]
                self.assertEqual(len(created), 5)
                self.assertEqual(log["failed"], [])
                self.assertEqual(sum("loom:urgent" in c["labels"] for c in created), 1)
                # Every report with an excerpt says that it was cut.
                cut = [c for c in created if self.PICKED + filler in c["body"]]
                self.assertEqual(len(cut), 4)
                for issue in cut:
                    self.assertIn(self.CUT, issue["body"])
                    issue["body"].encode("utf-8")  # raises on half a character

    def test_reports_fit_together_at_every_log_size(self):
        # Sizes between "cut to almost nothing" and "not cut at all", where a
        # limit that is too high or that miscounts escapes would let too much by.
        for filler in "x", '"', "\x1b", "\x85":
            for length in 6000, 12000, 23000, 36000:
                with self.subTest(filler=filler, length=length):
                    needs = self.compose_all(self.PICKED + filler * length)
                    value = f"NEEDS={_to_json(needs)}\0".encode("utf-8")
                    self.assertLessEqual(len(value), MAX_ENV_STRING)

    def test_largest_uncut_excerpts_fit_together(self):
        # Just under the limit in each way of spending it: nothing is cut.
        for name, filler in (("plain", "x" * 23900), ("control", "\x1b" * 3400),
                             ("next line", "\x85" * 3400), ("quote", '"' * 3400)):
            with self.subTest(filler=name):
                needs = self.compose_all(self.PICKED + filler)
                value = f"NEEDS={_to_json(needs)}\0".encode("utf-8")
                self.assertLessEqual(len(value), MAX_ENV_STRING)
                log = self.report(needs)
                bodies = [params["body"] for call, params in log["calls"] if call == "create"]
                self.assertEqual(sum(self.PICKED + filler in body for body in bodies), 4)
                self.assertFalse([body for body in bodies if self.CUT in body])


if __name__ == "__main__":
    unittest.main()
