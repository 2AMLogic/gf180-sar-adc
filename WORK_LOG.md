# Work Log

Merged pull requests and closed issues from the initial 30-day lookback (2026-09-07 onward). Earlier activity remains in GitHub history. Guide document maintenance PRs are excluded.

## Archives

- [2026-10](work_log/WORK_LOG_2026-10.md)
- [2026-09](work_log/WORK_LOG_2026-09.md)

## Entries

### 2026-12-31

- **PR #1498**: sim(adc-offset-mc): decision pass 22, 35 new raw draws; no verdict (#655)
- **PR #1497**: sim(adc-offset-mc): decision pass 21, 105 new raw draws; no verdict (#655)
- **PR #1489**: sim: 45-point grid of record for the corrected CDAC leg-load deck (#1471)
- **PR #1496**: sim(adc-offset-mc): decision pass 20, 180 new raw draws on ranks 13-30; no verdict (#655)
- **Issue #1471** (closed): Run the 45-point grid on the corrected CDAC leg-load deck (DR-0056, follow-up to #1319)
- **PR #1494**: sim(adc-offset-mc): decision pass 19, 495 new raw draws on ranks 13-28; no verdict (#655)
- **PR #1492**: sim(adc-offset-mc): decision pass 18, 150 new raw draws on ranks 13-30; no verdict (#655)
- **PR #1488**: sim(adc-offset-mc): decision pass 17, 225 new raw draws on ranks 13-30 (#655)

### 2026-12-30

- **PR #1483**: Remove the width-sweep collator's duplicate FFT parser override
- **PR #1486**: refactor(adc-enob-fft): consume the composer's numbers directly in the FFT record delta
- **PR #1429**: Bump Repo Skills 0.29.29 -> 0.31.2
- **PR #1484**: Share the DR-0014 sampling pair's stimulus and readout emitters
- **PR #1482**: refactor(drc): remove unused check_file wrapper from mim_contacts
- **Issue #1479** (closed): Remove the acquisition-width collator’s duplicate FFT parser override
- **Issue #1480** (closed): Remove Markdown round-trip from FFT record delta per-corner composition
- **Issue #1469** (closed): Share the stimulus and readout emitters for the DR-0014 sampling pair
- **Issue #1478** (closed): Remove the unused check_file wrapper from the MiM contact checker
- **PR #1337**: fix(sim): load gate deck CDAC legs with the extracted T-gate
- **Issue #1319** (closed): Resolve raw nside_cells_df overshoot at four functional gate-deck corners

### 2026-12-29

- **PR #1476**: sim(adc-offset-mc): decision pass 15, 20 new raw draws, first draws on ranks 27 and 29 (#655)
- **PR #1475**: sim(adc-enob-fft): re-run the extracted V_DD pair's ideal arm under open_pdks f6eeac7 (#617, partial)
- **PR #1473**: sim(adc-offset-mc): decision pass 14 record, no new draws; ranks 1-12 adoption refused (#655)
- **PR #1467**: docs(adc-offset-mc): decision stage pass 13 -- 115 raw draws on ranks 13-24, owed 6.6 reruns pass (#655)
- **PR #1428**: ci: verify the ngspice release tarball's SHA-256 before building it
- **Issue #1363** (closed): Verify the ngspice release tarball's SHA-256 before building it in CI

### 2026-12-28

- **PR #1466**: refactor(drc): build the MiM contact check and its control from one command
- **PR #1465**: docs(adc-offset-mc): decision stage pass 12 -- 385 raw draws on ranks 13-24, first failed shard (klayout-tools#11689), transient snapshot loss re-read clean (#655)
- **PR #1463**: evidence(sim): disposition the moved INL / DNL columns, accepted without attribution (#1459)
- **PR #1461**: docs(layout): disclose which extraction each post-layout sim result was measured on (#886)
- **PR #1462**: refactor(sim,adc-enob-fft): compute one FFT per corner in the ENOB noise report (#1455)
- **PR #1460**: refactor(sim): derive the save-vector list once per invocation and hand it to every deck
- **PR #1454**: sim(adc-inl-dnl): re-run the extracted INL/DNL V_DD-network pair on the current extraction; re-pin the vdd-full-pvt gate (#617)
- **PR #1458**: fix(layout): contact every MiM bottom plate through Via4 (MIMTM.10), not Via3
- **PR #1456**: docs(adc-offset-mc): decision stage pass 11 -- 340 raw draws on ranks 13-24, host client dev1524 refuses the maps as dev1254 did (#655)
- **PR #1457**: evidence(sim,adc-enob-fft): re-run the extracted ENOB/SFDR campaign on the current extraction (#1434)
- **PR #1356**: feat(sim): complete the 27-corner two-tone 1x extracted baseline
- **PR #1453**: test(sim): skip the explicit-clock ngspice control below the pinned ngspice floor (#1452)
- **PR #1405**: feat(drc): run the PDK's native gf180mcu.drc on adc_block and classify every firing rule
- **PR #1449**: refactor(sim): read each transported deck transcript once for attestation and scoring
- **PR #1450**: refactor(harness): resolve the scalar measurement plan once, copy it per supply (#1447)
- **PR #1448**: docs(adc-offset-mc): decision stage pass 10 -- 360 raw draws on ranks 13-24, host client refuses every stored map after #11270 (#655)
- **PR #1446**: sim(harness): bound the batch worker pool with --max-workers / --mem-per-worker-mb
- **PR #1443**: sim(adc-power): re-run the extracted power campaign on the current extraction (#1435)
- **PR #1444**: evidence(sim,adc-inl-dnl): re-run the extracted INL/DNL campaign on the current extraction (#1433)
- **PR #1440**: signoff: re-take the 117-corner block PEX on 4dbbb574, re-point 7.analog, join input hashes in --check (#867)
- **Issue #1464** (closed): Share MiM checker invocation between DRC cells and the planted Via3 control
- **Issue #1459** (closed): Disposition the INL / DNL measurements that moved between the September and 2026-12-28 V_DD-network re-takes (follow-up to #617)
- **Issue #886** (closed): docs(layout): disclose extracted campaign coverage after the MiM contact change
- **Issue #1455** (closed): Compute one FFT per corner in the ENOB noise report
- **Issue #1451** (closed): Reuse the validated save-vector list across a simulation grid
- **Issue #1419** (closed): layout: MiM bottom plates are contacted by Via3 (MIMTM.10 requires Via4); native deck does not flag it
- **Issue #1434** (closed): sim(adc-enob-fft): re-run the extracted ENOB/SFDR campaign on the current extraction (part of #886)
- **Issue #1348** (closed): Complete the 1× extracted FFT baseline at both tones for the remaining 23 corners
- **Issue #1452** (closed): test_sar_ctrl_gates_tb ExplicitClock regression test fails under ngspice-42 instead of skipping
- **Issue #1396** (closed): Run the PDK's native DRC deck on adc_block before the comparator resistor fix is drawn
- **Issue #1438** (closed): Read each transported deck transcript once for attestation and scoring
- **Issue #1447** (closed): Reuse the validated scalar measurement plan across supply requests
- **Issue #1445** (closed): sim(harness): batch fleet OOM-kills memory-heavy extracted decks at core-derived pool width and orphans jobs past the capacity window (blocks #1434/#1433/#1435)
- **Issue #1435** (closed): sim(adc-power): re-run the extracted power campaign on the current extraction (part of #886)
- **Issue #1433** (closed): sim(adc-inl-dnl): re-run the extracted INL/DNL campaign on the current extraction (part of #886)
- **Issue #867** (closed): Re-take the 117-corner block PEX and re-point T1 item 7 (analog), which reports input: CHANGED

### 2026-12-27

- **PR #1441**: sim(device-switch-ron): re-run the extracted switch R_on campaign on the current extraction (45/45)
- **PR #1442**: sim(dr0014-sampling): re-run the extracted sampling campaign on extraction 20261227-181227-015a77f8 (#1436)
- **PR #1439**: docs(adc-offset-mc): decision stage pass 9 -- 495 raw draws on ranks 13-24, pass-8 map request identity corrected (#655)
- **Issue #1437** (closed): sim(device-switch-ron): re-run the extracted switch R_on campaign on the current extraction (part of #886)
- **Issue #1436** (closed): sim(dr0014-sampling): re-run the extracted sampling campaign on the current extraction (part of #886)
- **PR #1431**: docs(adc-offset-mc): decision stage pass 8 -- 105 raw draws on ranks 13-24; pass-7 maps refused by klt 0.10 (#8390)
- **PR #1430**: fix(layout): clear SB.10 on the comparator load resistors with the 220 nm Poly2 halo
- **Issue #838** (closed): layout: clear SB.10 on the comparator load resistors with the fixed extraction deck

### 2026-12-26

- **PR #1424**: refactor(harness): share per-supply request staging between blocking and deferred PVT submits
- **PR #1423**: test(sar-logic): patch probe_common.subprocess.run in readout tests; drop the probe's test-only import
- **PR #1425**: perf(layout): skip the courtesy text launch in --check runs
- **PR #1418**: sim(sar-logic-timing-gates-bad): Stage D not launched a third time; the launch script checks the include it ships
- **PR #1417**: refactor: launch the batch-set submit through the shared klt process helper
- **PR #1362**: refactor: share nightly ngspice and PDK setup through local actions
- **Issue #1422** (closed): Share per-supply request staging between blocking and deferred PVT submits
- **Issue #1421** (closed): Patch the shared ngspice runner directly in readout tests and drop the probe’s test-only import
- **Issue #1420** (closed): Skip unused text report runs in layout --check
- **Issue #1414** (closed): Reuse the shared klt process and JSON handling for batch-set submissions
- **Issue #1357** (closed): Fetch Git history for the nightly stage 1 width-variant tests
- **Issue #1413** (closed): Bin-115 logs for #943: the pinned bytes are unrecoverable and runner klt 0.10.0 cannot reproduce them; decide whether to store a re-run as evidence
- **Issue #1360** (closed): Share the ngspice and PDK setup steps across the nightly-pdk.yml jobs

### 2026-12-25

- **PR #1412**: sim(sar-logic-timing-gates-bad): Stage D launch scripts and second capacity record; not launched (#303)
- **PR #1411**: sim(sar-logic-timing-gates-bad): Stage D pre-launch receipts (not yet launched)
- **Issue #1067** (closed): check_artifact_manifests.py verify stops at the artifact broker's per-caller rate limit after about 69 objects
- **Issue #593** (closed): Re-qualify device/comparator characterization records under open_pdks f6eeac7 (part of #515)
- **PR #1407**: Remove seven unread function parameters and one unused constant
- **Issue #1401** (closed): Remove seven unread function parameters and one unused constant in the flow and layout scripts
- **PR #1399**: refactor(lvs): retire gen_lvs_unit.py's unread EXPECTED_* constants
- **Issue #1398** (closed): run_lvs.py --check exits 2 on unmodified main with the workers' klt 0.10.12.dev16: device_classes declares 24 classes against the 19 pinned
- **Issue #1365** (closed): Remove the unread LVS expectation constants from gen_lvs_unit.py
- **PR #1390**: feat: check the ADC_BLOCK LEF abstract nightly for drift
- **Issue #1387** (closed): CI: run gen_adc_block_lef.py --check in the nightly job that has both the pinned klt and the PDK

### 2026-12-24

- **PR #1395**: refactor: remove seven unread locals and imports in five files
- **PR #1393**: refactor: remove five unread definitions in the batch harness, block partition, extracted-core MC and PEX scripts
- **Issue #1394** (closed): Remove unread locals and imports in the layout generators, post-route STA driver and two tests
- **Issue #1392** (closed): Remove unread definitions in the batch harness, block partition, extracted-core MC and PEX scripts
- **PR #1389**: feat(layout): move ADC_BLOCK's interface to its edges
- **Issue #1382** (closed): ADC_BLOCK: redraw so the analog inputs enter at one end of the strip and digital outputs on one long side
- **PR #1386**: feat: emit a LEF abstract of ADC_BLOCK from the as-drawn GDS
- **Issue #1381** (closed): ADC_BLOCK: the cell outline, a LEF abstract, and the analog pins at one end
- **PR #1383**: docs(spec): record offset goodness-of-fit check as not met
- **Issue #1369** (closed): Comparator offset goodness-of-fit: Anderson-Darling crosses its 5% critical value on the Linux seeded population

### 2026-12-23

- **PR #1334**: build(layout): adopt klayout-tools 0.10.0 for DRC, LVS and parasitic extraction
- **PR #1336**: docs(spec): pin the tap-pitch re-route as the shipped sar_ctrl macro
- **PR #1377**: fix(harness): collect a deferred submission from the directory given
- **Issue #1304** (closed): sar_ctrl: the f6eeac7 P&R re-route is byte-reproducible but differs from the committed macro — adopt it, or pin the committed trio as the shipped layout (from #754)
- **Issue #1376** (closed): sim harness: resolve deferred batch files from the --collect directory
- **PR #1375**: feat(harness): submit a batch PVT grid now and collect its record later
- **Issue #1373** (closed): sim harness: submit a batch PVT grid and write its record from a later session
- **PR #1372**: fix: record a deck submission digest that covers file contents
- **PR #1370**: test(sim): re-qualify comparator offset benches at f6eeac7 on the fleet
- **Issue #1371** (closed): sim/harness: a deck-transport record's request sha256 is identical across different experiments
- **PR #1366**: test: complete the low-rate 8-bit ADC runs on the extracted core
- **PR #1364**: feat(sim): add an 8-bit low-rate testbench and its first schematic results
- **Issue #1359** (closed): Characterize a low-rate 8-bit condition with no external reference parts

### 2026-12-22

- **PR #1354**: feat(sim): complete the extracted width two-tone screen grid
- **PR #1339**: Bump Repo Skills 0.29.20 -> 0.29.29
- **Issue #1347** (closed): Compare 1.5× and 1.75× acquisition widths at 2.97 V with two extracted FFT tones
- **Issue #1270** (closed): Compare ngspice defaults, tighter tolerance and Gear on the GF180 exact-tie deck

### 2026-12-21

- **PR #1352**: feat(sim): add extracted acquisition-leg width two-tone screen tooling and first points
- **PR #1351**: feat: add reproducible SAR-reserve fit calculation for adc_block area
- **PR #1350**: test(sim): record the isolated solver retry at sf_27c_2.97v
- **PR #1345**: fix: pass the selected PDK root to klt sim children as PDK_ROOT
- **PR #1346**: docs: refresh the roadmap to 2026-12-21
- **PR #1342**: refactor: count layout hash pins during the validation pass
- **PR #1340**: test(sim): record the exact-tie solver comparison results
- **Issue #1349** (closed): Determine which sar_ctrl reserve dimensions can reduce the assembled ADC_BLOCK area
- **Issue #1343** (closed): Harness: pass the pinned PDK to the klt client for batch stamp comparison
- **Issue #1341** (closed): Count layout hash pins during validation

### 2026-12-19

- **Issue #1226** (closed): Route the next ADC offset collection pass to a batch launcher with artifact-store access
- **Issue #1326** (closed): docs: three live cross-references still name the retired ERC pin 67d617f (and four controls, now five)

### 2026-12-18

- **PR #1333**: feat(erc): grade the substrate tie through asserted well_boxes
- **PR #1332**: docs: name the current ERC pin in layout toolchain cross-references
- **PR #1323**: build(erc): adopt klayout-tools 0.10.0 for analog supply checks
- **Issue #1327** (closed): erc: adopt well_boxes to grade the substrate tie, now that the pinned 0.10.0 release supports it

### 2026-12-17

- **PR #1331**: refactor(sim): attest deck reports once for scorer and summary
- **Issue #1330** (closed): sim: reuse fleet deck attestation results in the execution summary

### 2026-12-16

- **PR #1329**: Bump Repo Skills 0.27.8 -> 0.29.20

### 2026-12-15

- **PR #1321**: fix(sar-logic): clock the gate-level functional deck with explicit edge times; first complete 45-point grid (DR-0054)
- **PR #1324**: evidence(sar-logic): live klt synthesize and equiv verification run
- **PR #606**: docs(sim): scope the meas-floor note to the local backend
- **Issue #854** (closed): Fix cold-corner sequencing failures on sar_ctrl_a (tt_-40c ring degeneration, sf_-40c stall, ss_-40c wrong decision + sel overshoot)
- **Issue #659** (closed): Consolidate duplicated klt JSON-run wrappers onto flow_env.run_klt_json
- **Issue #605** (closed): comparator-kickback tb.json note: ~1 uV meas floor claim is stale under batch fleet (numdgt=10)

### 2026-12-10

- **PR #1317**: test(sar-logic): trace cold capture failures to unresolved clock edges
- **PR #1316**: docs(sar-logic): #854 Part B ss -40C trial-level probe (not ring, not eng init)
- **PR #1315**: fix(sar-logic): resolve --out-dir once so klt equiv gets absolute gate sources
- **PR #1313**: fix(sar-logic): resolve klt synth artifacts from the run-id dir first
- **PR #1311**: evidence(sar-logic): ph-ring hardening candidate A/B and --ring probe readout (Part of #854)
- **Issue #1314** (closed): synth_sar_ctrl.py: a relative --out-dir makes klt equiv fail with "gate source not found" after a successful synthesis
- **Issue #1312** (closed): synth_sar_ctrl.py: a stale flat .klt/synthesize artifact shadows this run's nested one, so a previous run's netlist is committed as this run's output
- **Issue #641** (closed): T1 item 3 (DRC clean, digital): clear the 208 endcap/filltie markers on the sar_ctrl macro and re-mint a clean klt drc envelope

### 2026-12-08

- **PR #1308**: fix(sar-logic): re-route the sar_ctrl macro at the deck's 15 um tap pitch -- 0 DRC violations, 3.digital to met (#1305)
- **PR #1306**: feat(sar-logic): re-qualify P&R, LVS, baseline STA and the no-net proof under open_pdks f6eeac7 on the heavy fleet, and re-pin signoff (#754)
- **Issue #1305** (closed): sar_ctrl: the digital macro fails the 0.9.0 deck's MV tap-distance rules (DF.13/DF.14, 15 µm) — 365 markers on the committed GDS, 391 on the re-route; 3.digital stays unmet (from #754)
- **Issue #754** (closed): Re-qualify the SAR-logic P&R/STA, parasitics and LVS reports under open_pdks f6eeac7 (part of #596)
- **PR #1302**: feat(sar-logic): fleet-job provenance and --supersedes for the flow drivers, with a repo-script payload

### 2026-12-07

- **PR #1301**: docs(sim): align the tie deck's wording with ratified DR-0033
- **PR #413**: spec(DR-0033): ratify DR-0033 and supersede DR-0029 (#363 Part B gate)
- **Issue #363** (closed): Reconcile the tie deck's DR-0029 citations: one stale claim to fix now (#337), one gated on DR-0033's sign-off
- **Issue #1295** (closed): Retire check:bash32 gate that guards vendored Loom scripts, not the ADC
- **Issue #1291** (closed): sim/harness: verify transient reached its stop time and suppress parsed values on aborted rows

### 2026-12-06

- **PR #1298**: chore(ci): retire the check:bash32 gate for the vendored Loom scripts
- **PR #1293**: fix(sim): never score a transient ok until it reached its stop time
- **Issue #1290** (closed): Reword *_conv_period_ns cadence descriptions in sibling SAR-logic timing manifests to specify the five-interval mean
- **PR #1294**: docs(sim): state *_conv_period_ns cadence as a five-interval mean

### 2026-12-05

- **Issue #817** (closed): Dedup: synth_sar_ctrl.py reimplements flow_env.working_tree_dirty
- **PR #1286**: Bump Repo Skills 0.27.4 -> 0.27.8
- **Issue #1287** (closed): Dedupe synth_sar_ctrl.working_tree_dirty against flow_env
- **PR #1288**: refactor(flow): use flow_env.working_tree_dirty in synth_sar_ctrl
- **Issue #1256** (closed): Retire .loom/resync-ignore pins for sync-labels.sh and verdict-staleness-guard.sh (upstream fixed in v0.20.82)
- **PR #1280**: chore(loom): retire the sync-labels and verdict-staleness-guard resync pins

### 2026-12-04

- **PR #1285**: fix(sar-logic): quote ngspice warning for wrapped --nodes names
- **Issue #1283** (closed): Reuse the normalized readout node name when matching ngspice warnings
- **PR #1282**: fix(sar-logic): derive functional deck header from conversion count
- **Issue #1281** (closed): Remove the hard-coded exhaustive coverage claim from the shared SAR functional deck header
- **PR #1274**: feat(sim): prepare the four-profile GF180 exact-tie batch comparison
- **PR #1276**: Bump Repo Skills 0.27.3 -> 0.27.4
- **PR #1273**: refactor(layout): share extract-report path conversion in klt_env
- **Issue #1272** (closed): Share the portable path conversion for LVS and parasitics extraction reports
- **PR #1268**: refactor(adc-offset-mc): build decision requests on screen_request
- **Issue #1264** (closed): Reuse the screening request builder for ADC offset decision runs
- **PR #1266**: fix(records): store portable paths in parasitics extraction summaries
- **Issue #1262** (closed): Parasitics extraction JSON exposes checkout paths and links to deleted staging netlists
- **PR #1269**: fix(layout): store portable paths in LVS extraction reports
- **Issue #1265** (closed): LVS extract JSON reports publish checkout paths and deleted temp-dir netlist paths (same defect as #1262)
- **PR #1261**: fix(records): keep machine identifiers out of parasitics and SAR-logic records
- **Issue #1255** (closed): Record writers outside sim/harness still publish platform.platform() and absolute PDK roots

### 2026-12-03

- **PR #1259**: refactor: route readout probe timestep aborts through classify_run
- **Issue #1258** (closed): Use the shared ngspice verdict for timestep aborts in the code-readout probe
- **PR #1254**: fix(sim): record a klt host id instead of hostname, login, PDK path
- **Issue #1252** (closed): Emit public environment provenance in new simulation records

### 2026-12-02

- **PR #1249**: refactor: remove unused runner_expr from the batch exporter
- **PR #1250**: refactor(sim): retire the standalone Markdown record writer
- **PR #1246**: docs: shorten klt_env module docstring to a shared-helpers overview
- **PR #1215**: Bump Repo Skills 0.26.1 -> 0.27.3
- **PR #1245**: chore: drop dead worktree:return script from package.json
- **PR #1240**: test(sim): fold dropped-prose render tests into the functional-gate record tests
- **Issue #1089** (closed): Remove the unused runner_expr helper from the batch exporter
- **Issue #1050** (closed): Remove the unused report.write_record helper and move its overwrite test to the artifact store
- **Issue #1243** (closed): Trim the refactor history from the klt_env module docstring
- **Issue #1242** (closed): Remove the retired worktree:return npm script
- **Issue #1235** (closed): Fold test_run_functional_gate_dropped_prose.py into test_run_functional_gate_record.py
- **PR #1244**: fix(erc): render record observations from case results instead of template prose
- **Issue #1239** (closed): Remove hardcoded passing verdicts from generated ERC records
- **PR #1237**: docs: trim the gate-netlist test header to the checks table and a §8 pointer
- **Issue #1233** (closed): Trim the duplicate toolchain guide from the SAR gate-netlist test header
- **PR #1232**: docs: restate sequencer rung-1 rationale per DR-0052 and re-mint dependent evidence
- **PR #1231**: refactor(sim): share artifact helper and CLI test base in test_batch
- **PR #1229**: refactor(sim): share write_testbench helper across PVT harness tests
- **PR #1228**: test: set up extracted-deck imports once and restore sys.path
- **Issue #1179** (closed): gen_adc_top.py: header rationale cites DR-0023's withdrawn "ships no 3.3 V library" premise — correct on next regeneration (DR-0052 follow-up)
- **Issue #1230** (closed): Share the corner-artifact fixture and mocked CLI harness across the batch tests
- **Issue #1227** (closed): Share the on-disk testbench fixture across the PVT harness tests
- **Issue #1223** (closed): Set up extracted-deck test imports once and restore the module search path
- **PR #1224**: docs(adc-offset-mc): record decision-stage resume pass 7 (4,560/22,050 raw draws) and its artifact manifest
- **PR #1222**: fix: resolve T-gate terminal legs in the layout pin connectivity check
- **PR #1219**: refactor: share the DC verifiers' PVT sweep and CLI tail
- **Issue #1218** (closed): verify_layout_pin_dc.py finds no pinp/pinn bottom plates on any extraction since 20260806-193910 -- reaches_fourth_leg_t_gate_source fails on the current netlist
- **Issue #1214** (closed): Share DC-op PVT sweep and CLI scaffolding in gen_extracted_core_tb.py across the two DC verification scripts
- **PR #1220**: refactor(sim): share the KLayout import fallback across the layout tests via _loadmod.stub_klayout
- **Issue #1217** (closed): Share the KLayout import fallback across five layout tests
- **PR #1213**: docs(adc-offset-mc): record decision-stage resume pass 6 (3,985/22,050 raw draws) and its artifact manifest
- **PR #1212**: refactor(layout): share the ERC/power --verify loop and pre-run bootstrap
- **PR #1207**: refactor: share the STA drivers' klt request write and per-corner sweep in flow_env
- **PR #1210**: refactor(layout): centralize klt bootstrap and generator check
- **PR #1209**: refactor(drc): retire the generators' SEEDED_VIOLATIONS copies
- **Issue #1211** (closed): Deduplicate ERC and power runner --verify and pre-loop setup in layout/klt_env.py
- **Issue #1206** (closed): Share run_klt_request and run_sta_corner_sweep in flow_env.py across the two STA drivers
- **Issue #1203** (closed): Share require_klt and --verify-generators in layout/klt_env.py across the layout runners
- **Issue #1079** (closed): Remove the stale DRC expectations from the proof-cell generators
- **PR #1205**: docs(adc-offset-mc): record decision-stage resume pass 5 (3,300/22,050 raw draws) and its artifact manifest
- **PR #1204**: refactor: share the se-tagged deck skeleton and CLI across the extracted #13 generators
- **PR #1200**: refactor(parasitics): share the transient staircase deck skeleton across the ex-tagged scripts
- **PR #1201**: refactor(parasitics): drop last split-module reloads, share the MC chain
- **Issue #1202** (closed): Share se-tagged deck assembly and CLI across the three extracted #13 testbench generators
- **Issue #1196** (closed): Share transient staircase deck assembly across the three ex-tagged parasitics scripts
- **Issue #1199** (closed): Reuse shared gen_extracted_core_tb imports and conversion_chain_lines in mc_extracted_core.py and gen_extracted_timing_budget_tb.py

### 2026-12-01

- **PR #1197**: docs(adc-offset-mc): record decision-stage resume pass 4 (2,665/22,050 raw draws) and its artifact manifest
- **PR #1195**: refactor(parasitics): dedupe regeneration decks, reuse G.gtop
- **PR #1192**: docs(adc-offset-mc): record decision-stage resume pass 3 (2,270/22,050 raw draws) and its artifact manifest
- **Issue #1194** (closed): Share deck assembly and G.gtop in measure_extracted_regeneration.py
- **Issue #1193** (closed): Friction protocol: file the klayout-tools issue for `klt sim --attach`'s exact-`batch-shards.json` basename requirement
- **PR #1190**: docs(adc-offset-mc): record #655 decision resume pass, raw draws only
- **PR #1189**: refactor(layout): share the Toolchain/Failures/Timestamp record sections in klt_env; open records with "x"
- **PR #1187**: docs(signoff): document the analog item-9 re-attest for an inventory membership edit
- **PR #1175**: chore: resync installed Loom surfaces
- **Issue #1186** (closed): Share layout record Markdown sections and exclusive append-only write in klt_env
- **Issue #1183** (closed): Document how to re-attest analog item 9 after adding or removing a testbench inventory entry
- **Issue #1181** (closed): signoff: `--attest 9`'s cold_start check and `--regen`'s item-9 preflight are circular once an item-9-attested file moves
- **Issue #1180** (closed): Share the klt_env file hasher in sim/ tools instead of three local sha256 copies
- **Issue #1177** (closed): adc-offset-mc campaign grader: three unguarded edge cases abort the decision / Claim-B path on an incomplete corner set
- **Issue #1174** (closed): Installed Loom surfaces are missing judge-docs-only-fast-path.md, so the docs-only fast path fails closed on every Guide tick
- **Issue #1162** (closed): ci.yml INVENTORY: document the check:bash32 gate and re-attest T1 item 10
- **Issue #781** (closed): docs(environment-setup §3): cites DR-0045's OSU listings as a committed record before DR-0045 exists on main
- **Issue #765** (closed): DR-0023's 'no 3.3 V-device standard-cell library' premise does not reproduce at open_pdks f6eeac7 (OSU gp9t3v3 / gp12t3v3 ship)
- **PR #1185**: fix(adc-offset-mc): harden the decision grader and Claim B builder; record the decision-stage gate and fleet submission (raw draws, no verdict)
- **PR #1184**: docs(signoff): order the item-9/10 hand re-attest and document the analog-9 bridge
- **PR #1182**: refactor(sim): bind the three record-stamping modules' file hasher to klt_env; re-pin T1 item 9
- **PR #1178**: feat(adc-offset-mc): record the 45/45 #655 screening stage and fix the decision size at N = 490
- **PR #1176**: feat(adc-offset-mc): add the offset-MC campaign grader, decision-request generator and sharded screening evidence
- **PR #1167**: docs(ci): list check:bash32 in the INVENTORY, re-attest T1 item 10
- **PR #771**: spec(DR-0052): correct DR-0023’s 3.3 V library premise and reaffirm the device rating
- **PR #1172**: docs(signoff): correct the item-10 footnote to match the committed envelope
- **PR #1170**: docs: correct the no-false-positive claim in the bash-3.2 checker
- **PR #1169**: evidence(signoff): widen T1 item 10's python-syntax attestation to scripts/ and re-grade
- **Issue #1171** (closed): signoff/README.md's [^item10] footnote overstates what the item-10 envelope attests (five commands vs four; lists signoff/README.md as a present-file check)
- **Issue #1168** (closed): check_bash32_case_modifiers.py overstates its no-false-positive rationale (nested array subscript with the arithmetic comma operator)
- **Issue #1166** (closed): T1 item 10 inventory: python-syntax attestation does not byte-compile scripts/, though check:syntax does

### 2026-11-30

- **PR #1165**: fix: widen check:bash32 matcher to catch pattern-selecting and indirect case modifiers
- **PR #1163**: fix(loom): replace bash-4 ${var,,} with tr in two installed scripts
- **PR #961**: ci(nightly-pdk): add a klt-parasitics job for run_extract_parasitics.py --check
- **Issue #1164** (closed): check:bash32 misses the pattern-selecting and indirect bash-4 case modifiers (${v^^[aeiou]}, ${!v,,})
- **Issue #1116** (closed): Vendored Loom payload reintroduces a Bash 4-only ${var,,} in verdict-staleness-guard.sh
- **Issue #958** (closed): No CI job exercises layout/adc-top/parasitics/run_extract_parasitics.py against real klt
- **PR #1104**: test: verify guard-ring geometry and contact errors in nightly CI
- **Issue #1110** (closed): Committed .loom/ role files are older than the dispatched ones; guide.md cannot render the committed WORK_PLAN.md region
- **Issue #1102** (closed): Test rectangular guard-ring geometry and both zero-contact errors in nightly layout CI

### 2026-11-29

- **PR #1030**: fix: derive SPEF timing record exit status; reconcile aliased nets
- **Issue #1028** (closed): sar_ctrl SPEF timing: reconcile AC 2's 11 drivers, bounded README/signoff claim, fix renderer contradiction (part of #486)
- **Issue #486** (closed): Retry SAR extracted timing after SPEF alias and annotation capability fixes
- **PR #1157**: docs: budget per-corner ADC offset decision runs
- **PR #1153**: chore: resync installed Loom surfaces
- **Issue #1032** (closed): sim/adc-offset-mc README 6.7 prerequisites budget only the screening stage, not the per-corner decision runs 6.3 now requires

### 2026-11-28

- **PR #1026**: spec: ratify DR-0038 option 1 — offset graded as 3σ about the mean (#655)
- **PR #1039**: fix: require two parsed draws for the Monte Carlo null control
- **PR #1152**: refactor(flow): share one append-only record writer across drivers
- **PR #1151**: refactor(signoff): share compound-citation traversal and check its shape from both sides
- **PR #1150**: refactor(layout): share tap/tie strip drawing in geometry.draw_tap_strip
- **PR #1147**: docs(sim): add dated erratum for the DR-0014 pair-5 first-attempt record
- **PR #1145**: test(sim): add layout/ to sys.path in ToolchainRecordTests so it passes in isolation
- **PR #1144**: refactor(harness): deduplicate timeout recording, provider lookup and klt CLI setup
- **PR #1142**: refactor: share one conversion-chain emitter for the ex-tagged decks
- **PR #1141**: fix(flow): report unreported STA slack as FAIL instead of crashing
- **PR #1138**: refactor: share pinned toolchain and case-report writers in klt_env
- **PR #1120**: fix(layout): drop stale body narrative from block-level LVS reference headers
- **Issue #1036** (closed): mc_extracted_core: a one-draw null control is vacuous but passes
- **Issue #1148** (closed): Share append-only record writing and klt sta request/verdict helpers in design/sar-logic/flow/flow_env.py
- **Issue #1149** (closed): Share compound-citation traversal, structure checks, and JSON I/O helpers in signoff/run_signoff.py
- **Issue #1143** (closed): check-main-clean.sh exits 3 on the untracked token-pool file .loom/account-ranking.codex (loom-managed .gitignore block lacks the pattern)
- **Issue #1140** (closed): Requalification note 595 says record 20261020-231430-0bf0747 carries no measurement table; it carries a 27-row table
- **Issue #1139** (closed): Share contacted tap/tie strip drawing in layout/adc-top/lib/geometry.py and filter uncontactable tie slivers
- **Issue #1137** (closed): ToolchainRecordTests fails when run in isolation: relies on an earlier class for layout/ on sys.path
- **Issue #1135** (closed): Share timeout point recording, fleet-provider lookup, and klt CLI setup in sim/harness/
- **Issue #1134** (closed): Share conversion-chain and schematic-control assembly in gen_extracted_core_tb.py
- **Issue #1133** (closed): Share klt.sta.request/1 builders and the corner-pass predicate in design/sar-logic/flow/flow_env.py
- **Issue #1129** (closed): Share pinned toolchain provenance and case-report writers in layout/klt_env.py
- **Issue #1117** (closed): Block-level LVS reference headers still claim PMOS bodies are off vdd and NMOS bodies on vsubs
- **PR #1136**: fix(sim): reuse the shared corner-table reader in DR-0014 deltas
- **Issue #1130** (closed): signoff: re-run the unclosed-file warning count on main once #1126 merges
- **Issue #1127** (closed): Reuse the shared corner-table reader in DR-0014 requalification

### 2026-11-27

- **PR #1131**: fix(signoff): wrap run_signoff.py's bare open() calls in with blocks
- **PR #1126**: refactor(signoff): scope each --selftest overlay to its own temporary directory
- **PR #1124**: docs(adc-top): correct generator prose on Nwell taps and the comparator's substrate tie
- **Issue #1128** (closed): signoff: close the file handle in run_signoff.py's json.load(open(...)) sites
- **Issue #1121** (closed): Release each signoff self-test scratch directory after its case finishes
- **Issue #1119** (closed): Generator prose still says the stand-alone comparator keeps untapped bodies and unnamed PMOS-body nets
- **PR #1125**: docs: drop stale stand-alone comparator claim from klayout-tools#555 known-limitations row
- **Issue #1123** (closed): README known-limitations row still says the stand-alone comparator's body is unnamed
- **PR #1118**: fix(layout): drop stale device narrative from leaf-cell LVS reference headers
- **PR #1115**: refactor(adc-top): share one emit_deliverables loop across generators
- **PR #1112**: refactor(sar-logic): STA drivers import datetime directly, not via synth_sar_ctrl
- **PR #1107**: fix: isolate temporary specs for overlapping power checks
- **Issue #1114** (closed): Remove stale device descriptions from generated leaf-cell LVS headers
- **Issue #1111** (closed): Share the two-stream block emission loop between gen_adc_top.py and the two layout candidate generators
- **Issue #1108** (closed): Drop stale synth_sar_ctrl imports from the SAR-logic STA drivers
- **Issue #1106** (closed): Replace shared power-check scratch directory with a per-run temporary directory
- **PR #1101**: refactor: share guard ring layer drawing
- **Issue #1100** (closed): Share the layer, contact-array, and label drawing core between draw_guard_ring and draw_notched_guard_ring
- **PR #1073**: evidence(sim,signoff): clean-tree switch-Ron retake, item 8 re-attest
- **PR #1098**: refactor(layout): share the klt lvs request JSON writer in netlist.py
- **PR #1095**: refactor(layout): share the extract verification core between proof cell and block checks
- **PR #1097**: refactor(layout): launch each generator once per DRC/LVS --regen
- **PR #1096**: refactor: reuse library_and_core in the three se-tagged generators
- **PR #1093**: docs: point README scipy prerequisite at the recorded 1.17.0 floor
- **Issue #1066** (closed): Re-take the governing extracted device-switch-ron record on a clean tree with installer provenance and repoint its summary citation
- **Issue #1094** (closed): Share klt lvs request JSON emission in layout/adc-top/lib/netlist.py
- **Issue #1092** (closed): Share the extraction and netlist verification core between run_extract and run_block_extract
- **Issue #1087** (closed): Run each layout generator once per DRC or LVS regeneration
- **Issue #1091** (closed): Reuse library_and_core in the extracted FFT, INL/DNL, and power deck generators
- **Issue #1088** (closed): Remove the obsolete SciPy pin follow-up from the README prerequisites
- **PR #1086**: fix(layout): fail fast on acq-leg candidate scales the DR-0050 fold cannot pair
- **PR #1084**: fix: retry interrupted artifact downloads from byte zero
- **PR #1085**: feat(sim): enable batch deck transport for comparator offset sampling
- **PR #1083**: refactor(layout): share corridor checks and drawing for Poly2 and Metal2 stitches
- **PR #1075**: fix: retry artifact-broker 429s and report verify progress
- **PR #1081**: refactor: tie the decode banks' shared nets through geo.stitch
- **Issue #1080** (closed): acq-leg layout candidates at the six sweep scales no longer build since the DR-0050 fold
- **Issue #1074** (closed): check_artifact_manifests.py verify ends the whole sweep on one stalled presigned GET (600 s), with no transfer retry
- **Issue #1076** (closed): Share the corridor check and strap drawing core between geometry.stitch and geometry.stitch_metal2
- **Issue #1071** (closed): Use the checked Poly2 stitch for the five decode-bank connections
- **PR #1078**: refactor(sim): share one klt sim invocation between corner and deck submits
- **Issue #1070** (closed): Share the single-request klt sim invocation between corner and deck submissions

### 2026-11-26

- **PR #1068**: feat(sim): record the PDK installer in records; re-run device grids with it
- **Issue #599** (closed): Re-qualify device-* characterization records under open_pdks f6eeac7 (part of #593)
- **PR #1052**: feat(sim): klt deck transport; re-qualify last device decks on f6eeac7
- **PR #1063**: refactor: bind SAR controller bench nets by port name
- **PR #1060**: fix: probe host ngspice only for local simulations
- **Issue #1061** (closed): Bind SAR controller instance ports by name in all three bench generators
- **Issue #1057** (closed): Probe host ngspice only when the simulation harness selects local execution
- **PR #1056**: fix(sim): preserve later measurements after multiline corner errors
- **PR #1059**: docs(parasitics): say which resistor side the ideal shadow reads
- **PR #1054**: docs: call the parasitics ideal-shadow reference shared, not copied
- **PR #1055**: fix: assert sorted comparator device inventories are equal in schematic test
- **PR #1045**: refactor: define the ideal-shadow sources once for both ADC benches
- **PR #1049**: fix(loom): stream config tiers to jq over stdin
- **PR #1047**: fix: teach _wire_pin() the XCMP_pon/XCMP_pop load-pin spelling
- **PR #1041**: refactor: share klt reports, version probes, and LVS extraction
- **PR #1042**: fix: take the power deck's conversion count from PWR_CONV_PER_LEVEL
- **PR #1040**: test: detect copied voltage matchers in extracted decks
- **PR #1033**: refactor: share one node-voltage matcher between the harness and extracted decks
- **Issue #1053** (closed): Share the corner-table reader so multiline errors do not truncate simulation comparisons
- **Issue #1058** (closed): Clarify which side of the input resistors the extracted ideal shadow reads
- **Issue #1046** (closed): docs: five parasitics prose sites still call the ideal-shadow reference a verbatim copy
- **Issue #1051** (closed): Compare sorted comparator device inventories directly to catch unequal copy counts
- **Issue #1043** (closed): Share the ideal DAC reference between schematic and extracted ADC benches
- **Issue #1048** (closed): tooling: create-pr.sh exits 126 on the dispatch host: the config merge hands jq a defaults tier larger than the argv limit
- **Issue #1044** (closed): layout: gen_extracted_core_tb cannot wire ADC_BLOCK: the extractor now names the comparator load pins XCMP_pon/XCMP_pop, _wire_pin() only knows XCMP.pon/XCMP.pop
- **Issue #1038** (closed): Consolidate open-coded klt report, version, and extract calls in DRC/LVS runners onto klt_env
- **Issue #1031** (closed): Derive the ADC power deck's conversion count from its timing constant
- **Issue #1035** (closed): Make the extracted-deck matcher regression test catch an identical private copy
- **Issue #1027** (closed): Share waveform reference parsing so extracted decks retain numeric nodes
- **PR #1034**: fix: require a varying mismatch-on population in the MC null control
- **PR #1025**: docs: shorten acq-leg generator docstring, retire stale 296-device claim
- **PR #1023**: test(sim): check ADC_TGATE FET terminals by leg-set membership
- **PR #1022**: refactor: share staircase stimuli across schematic and extracted ADC benches
- **PR #1021**: fix: pass sta_rid in dropped-prose gate render test helper
- **PR #1017**: fix: validate SAR controller extract and LVS reports before writing
- **PR #1014**: fix: reuse the characterization-summary table parser in the README status check
- **Issue #1029** (closed): Reject two frozen populations in the extracted-core Monte Carlo null control
- **Issue #1024** (closed): Shorten the acquisition-leg generator docstring and retire its 296-device claim
- **Issue #1020** (closed): Check ADC_TGATE source and drain nodes directly against extracted resistor legs
- **Issue #1019** (closed): Share INL/DNL and power staircase stimuli between schematic and extracted decks
- **Issue #1018** (closed): Fix red main CI: pass required sta_rid in test_run_functional_gate_dropped_prose._render()
- **Issue #1016** (closed): Consolidate open-coded klt extract/lvs calls and remove dead leftovers in run_sar_ctrl_lvs.py
- **Issue #1013** (closed): Reuse the characterization table parser in the README status check
- **Issue #1012** (closed): Fix missing sta_rid in four nightly stage 1 gate-render tests

### 2026-11-24

- **PR #991**: fix: derive gate-record ifnone drop prose from corner evidence
- **PR #972**: refactor(lvs): consolidate the three klt extract calls into one ToolingError-raising helper
- **PR #1010**: fix(sim): drop stale ENOB figure from adc-enob-fft manifest note
- **PR #1011**: test: assert --check skips record-only probes in all four layout runners
- **PR #1003**: docs: update DR-0015 citation to renamed adc-top README heading
- **PR #1009**: docs: make stale comparator-cell plural singular in friction table
- **Issue #988** (closed): Gate replay record still reports 20 ifnone drops per corner when its evidence counts differ
- **Issue #968** (closed): Consolidate three klt extract calls in the LVS runner so malformed JSON gets one tooling error
- **Issue #996** (closed): sim/adc-enob-fft: testbench manifest note hard-codes a stale '8.005 bits worst' ENOB figure into every minted record
- **Issue #1007** (closed): No test asserts the --check guard on record-only probes in the four layout runners
- **Issue #998** (closed): DR-0015 cites a layout README section title that no longer exists ("why there are two comparator cells")
- **Issue #1008** (closed): One stale 'comparator cells' plural left at layout/adc-top/README.md:1362

### 2026-11-23

- **PR #1006**: docs: make comparator prose singular after the nores removal
- **PR #1004**: perf: skip record-only git probes in ERC and power --check
- **PR #1005**: evidence(sim): re-qualify switch-leakage and switch-ron schematic under pinned PDK
- **PR #1001**: refactor: share toolchain provenance and skip it in DRC/LVS --check
- **PR #997**: refactor: remove the redundant comparator_nores layout variant
- **PR #978**: evidence(sim,layout): fold-stream campaign re-takes (INL/DNL, ENOB/FFT, settling, switch-ron, block PEX) + disjoint-convention economy re-take
- **PR #995**: test: assert guard capacitor tracks the settle delay
- **PR #984**: Compute the SAR guard capacitor from the documented settle delay
- **PR #992**: test: pin rendered klt toolchain quotes to flow toolchain.json
- **PR #979**: chore(design): drop dead TRACK_SW_* constants and fix stale adc_tgate_dum comments
- **PR #980**: feat: clean-tree SDF/gate-level replay pair and working --sta-rid for 7.digital
- **PR #994**: test: pin the SPEF record's layout toolchain quote to layout/toolchain.json
- **PR #986**: test: add render tests for the SDF-mint and gate-replay evidence drivers
- **PR #987**: refactor: remove sim-harness's 15 unused CLI evidence-override flags; statistical_convention moves to the manifest route
- **PR #975**: refactor: remove always-empty merges plumbing from LVS reference generators
- **PR #983**: docs(adc-power): quantify mid-code power sensitivity to ngspice
- **PR #985**: refactor(sar-logic): dedupe the ngspice probe harness into probe_common
- **Issue #1000** (closed): Three stale 'comparator cells' plurals left by the comparator_nores removal (#774 / PR #997)
- **Issue #1002** (closed): ERC and power runners still build their toolchain record during --check
- **Issue #999** (closed): Skip record-only toolchain probes in DRC and LVS --check runs
- **Issue #774** (closed): Remove comparator_nores layout variant: its LVS reference is a strict subset of the full comparator case
- **Issue #940** (closed): layout: adopt the decode-bank shared-S/D fold (bank-fold-2x) -- PEX, power re-baseline and campaign re-takes
- **Issue #989** (closed): Lock the SAR guard capacitor's derivation with a generator test
- **Issue #981** (closed): Derive the SAR code-settling capacitor from the documented guard delay
- **Issue #990** (closed): Record prose hardcodes the klt toolchain pin (`0.8.0`) with no test pinning it to toolchain.json
- **Issue #769** (closed): Remove three unused TRACK_SW constants and correct the adc_tgate_dum source comments
- **Issue #949** (closed): Clean-tree re-run of the SDF/gate-level drivers, and wire or drop run_functional_gate.py --sta-rid
- **Issue #993** (closed): Pin the klayout-tools quote in sta_postroute_spef_record.py prose to layout/toolchain.json
- **Issue #971** (closed): Render tests for the two #645 SDF/gate-level evidence drivers (sdf_sar_ctrl.py, run_functional_gate.py)
- **Issue #810** (closed): Remove the sim-harness's 15 never-used CLI evidence-override flags: one of them is why Monte Carlo records print "not a distribution claim"
- **Issue #776** (closed): Remove the always-empty merges plumbing from the LVS reference generators
- **Issue #952** (closed): adc-power: the mid-code (f050) per-block power windows are engine-sensitive (ngspice 46 -> 47 moves p_total_f050 up to 8.5 % per corner; worst case unchanged)
- **Issue #973** (closed): Consolidate duplicated ngspice probe harness across probe_cmp_convergence.py and probe_code_readout.py
- **PR #977**: sim(adc-enob-fft): record erratum for #943 Sec 4 N=64 ss_125c baseline verdict
- **PR #970**: sim(adc-enob-fft): re-size class-A/B deciding measurements to a two-tone 256-sample capture
- **PR #947**: feat(layout): adopt the decode-bank shared-S/D fold (DR-0050, -10.26% block area)
- **PR #945**: evidence(sar-logic): SDF-annotated gate-level re-run of the functional suite; 7.digital met
- **Issue #976** (closed): Follow-on from PR #970 — correct the 61.09 dB baseline verdict
- **Issue #943** (closed): ENOB/SFDR: re-size the class-A/B deciding measurements to N=256 with a second tone (C1 failed two of three pass conditions)
- **Issue #748** (closed): Remove sta_sar_ctrl.py: superseded pre-route STA driver
- **Issue #645** (closed): T1 item 7 (post-layout verification, digital): SDF-annotated gate-level re-run of the sar_ctrl functional suite on the routed netlist
- **PR #967**: test(sim): assert every committed klt_sim manifest carries a current pin
- **PR #944**: docs(sim): 256-sample extracted re-capture and solver check; C1 fails two of three pass conditions
- **Issue #965** (closed): sim/harness: a stale klt_sim_pin is only caught at batch-submit time, not in CI
- **Issue #935** (closed): ENOB/SFDR: run the C1 measurement the #800 ranking put first (256-sample extracted re-capture at the cold governing corner on the baseline netlist, C2 folded in)
- **PR #951**: fix(sim,harness): refuse a klt_sim manifest whose pin doesn't cover the analyses/measure pair
- **Issue #948** (closed): sim/harness: a klt_sim block can silently drift from the local analyses it mirrors

### 2026-11-22

- **PR #962**: refactor(flow): finish migrating unpinned sar-logic scripts onto flow_env
- **PR #959**: Route remaining parasitics stragglers through gen_extracted_core_tb helpers
- **PR #957**: refactor(layout): finish migrating run_extract_parasitics to klt_env
- **PR #956**: evidence(sim): re-qualify adc-inl-dnl V_cm-network arm under f6eeac7; close out #594
- **PR #953**: feat(sim): re-qualify adc-power V_cm-network and acq-leg candidate decks under open_pdks f6eeac7
- **PR #942**: feat(sim): carry adc-rail-current's summed-rail current to the batch fleet and re-mint its record on f6eeac7
- **Issue #960** (closed): Finish migrating unpinned sar-logic flow scripts onto flow_env and remove sta_postroute_spef.check_capabilities
- **Issue #955** (closed): Finish migrating run_extract_parasitics.py onto klt_env and remove its dead pdk=None path
- **Issue #954** (closed): Consolidate remaining pvt_preamble, meas, and shadow_dac_and_error stragglers onto gen_extracted_core_tb
- **Issue #939** (closed): sim/adc-rail-current: replace the 'let isum' analysis step with measurements[].expr so the summed supply current runs on the batch fleet
- **Issue #594** (closed): Re-qualify ADC-level records (INL/DNL, ENOB, power, offset MC) under open_pdks f6eeac7 (part of #515)

### 2026-11-21

- **PR #941**: feat(layout): decode-bank shared-S/D fold candidate + current-floorplan area accounting (issue #936)
- **Issue #936** (closed): layout: next area iteration toward the ratified < 0.1 mm^2 - re-take the per-sub-block area accounting on the current floorplan and build one decode-bank lever as a measured candidate

### 2026-11-20

- **Issue #934** (closed): Reconcile the T1 tracker #640 and the stale park records on its row issues (#641, #645, #652, #594, #643)

### 2026-11-19

- **PR #929**: feat(sim): publish the block-PEX report for signoff item 7 without a stored duplicate
- **Issue #927** (closed): Block-PEX records over-count their own artifact manifest: the Stored-evidence table lists an object the manifest drops
- **PR #926**: Rebuild PR #851 on current main: regenerate the resistor-column-gap fix's whole evidence chain (issue #890)
- **Issue #890** (closed): Rebuild PR #851 (issue #838 resistor-column sab.space.1 fix) on current main: the fix applies cleanly, its evidence chain does not

### 2026-11-18

- **PR #921**: docs(economy): note the DR-0048 -> DR-0049 renumber behind record 20261117-203922-0986aeb's citation
- **Issue #922** (closed): No check validates that a bare DR-NNNN citation resolves to the record it means
- **Issue #920** (closed): Economy record 20261117-203922-0986aeb cites DR-0048 for the tap lattice, which now resolves to an unrelated record
- **PR #897**: feat(layout): draw the latch-up tap lattice — per-row substrate ties and extra well taps (DR-0048)
- **Issue #885** (closed): layout: draw the substrate-tap / well-tap lattice the 0.8.0 deck's DF.13/DF.14 tap-distance rules demand
- **PR #918**: feat(sim): make the issue-910 E1 T-gate load-swap probe re-runnable via --tgate-load
- **Issue #913** (closed): Make the issue-910 E1 extracted-T-gate load-swap probe deck re-runnable (headline benign-demo number is a prose-described hand edit)
- **PR #915**: fix: diagnose unresolvable --nodes names per-table in code readout probe
- **Issue #911** (closed): probe_code_readout.py: subcircuit-internal node vectors are unreachable from the ngspice control block
- **PR #912**: docs(sim): root-cause above-rail ringing (sel_hi_n legs, cmpo), demonstrate benign into the extracted T-gate load
- **Issue #910** (closed): Analog: standard-cell outputs ring above VDD at slow-NMOS cold corners (sel_hi_n legs, cmpo) — root-cause, then demonstrate benign into a real T-gate load or fix
- **PR #908**: fix: declare parasitics' pre-convention record names by exact file in check:layout-pins
- **Issue #905** (closed): check:layout-pins: the declared pre-convention slug shape can still mask a newest FAIL within one date in layout/adc-top/parasitics/records

### 2026-11-17

- **PR #904**: fix: layout-pins record check fails closed on undeclared record names, reads sar_ctrl verdict
- **Issue #902** (closed): check:layout-pins part 2 silently stops verifying a records family when its newest .md is not a recognised verdict record
- **PR #900**: check: re-derive layout evidence manifests' hash pins in CI
- **Issue #898** (closed): check:ci does not verify the layout evidence manifests' own hash pins
- **Issue #896** (closed): DRC-clean claims are graded at the unreleased 0.6.0 deck; the released 0.8.0 deck reports 2694 violations on the pinned adc_block bytes (incl. 2308 contact.width.1, a core-rule re-score)
- **Issue #894** (closed): sim: re-run switch R_on (ADC_TGATE leaf) extracted campaign over the post-implant PEX netlist (#886)
- **PR #889**: fix(layout): draw source/drain implant regions so comp.coverage.1 clears under the klt 0.8.0 deck
- **Issue #836** (closed): layout: draw source/drain implants so comp.coverage.1 (DF.12) passes under the klt 0.8.0 deck
- **PR #892**: fix: alias EXIT_NOT_STORED in run_pex_adc_block.py to evidence_store's constant
- **Issue #891** (closed): run_pex_adc_block.py keeps a local EXIT_NOT_STORED literal instead of aliasing evidence_store's
- **PR #888**: evidence(sim): trace dropped committed duplicates in the record, unify the not-stored exit
- **Issue #884** (closed): evidence-store writer: untested git-absent branch, untested all-duplicates leg, and no record trace for dropped duplicates
- **PR #875**: evidence(sim): re-run vdd-switching-event and vdd-full-pvt schematic grids under open_pdks f6eeac7
- **PR #882**: sim/harness: retain the partial ngspice transcript on a timed-out point
- **Issue #879** (closed): sim/harness: a timed-out point discards ngspice's partial transcript, storing a 19-byte stub instead
- **PR #878**: sim: record tranche-7 sar-logic-timing-gates-tie re-qualification (39/45 ok)
- **Issue #777** (closed): Re-qualify sar-logic-timing-gates-tie on the regenerated deck under open_pdks f6eeac7 (part of #753)
- **Issue #518** (closed): nightly-pdk: confirm ciel -l gf180mcu_fd_pr install still provides libs.ref standard-cell SPICE for gate-level replay tests
- **PR #830**: layout: add --verify-generators control-cell reproducibility check
- **Issue #821** (closed): No automated check that the control-cell generators still reproduce their committed GDS
- **PR #871**: docs(sim): record the tranche-7 sar-logic-timing-gates-tie attempt (22/45 ok, capacity-voided, nothing committed)
- **PR #873**: docs(layout): re-anchor adc-top README Results' top-of-chain block on the #837 records and hashes
- **Issue #869** (closed): layout/adc-top/README.md § Results: the 'Latest records' block is now stale at the top of the chain (3 unlinked 20261116 records, wrong adc_top.gds hash)

### 2026-11-16

- **PR #866**: fix(layout): tile S/D contacts as CO.1 exact squares, shrink the riser cut to 220 nm
- **PR #865**: docs: link the two intervening DRC/LVS record pairs in adc-top README Results
- **Issue #853** (closed): layout/adc-top/README.md § Results: the "Previous records" line skips two intervening DRC/LVS record pairs
- **Issue #837** (closed): layout: replace source/drain contact bars with CO.1 exact-square arrays (contact.width.1 under klt 0.8.0)
- **Issue #833** (closed): Re-derive comparator-budget-memo §5 kickback under DR-0014 bottom-plate sampling
- **PR #849**: docs(sim): re-derive comparator-kickback under DR-0014 on the built 18.254 pF array
- **Issue #860** (closed): Issue #833's title and body carry literal uXXXX escapes instead of the characters (and they propagate into WORK_PLAN.md)
- **PR #841**: docs: re-point device-switch-ron citations to the clean-tree re-take
- **Issue #820** (closed): devchar §2.1 and the timing memo cite a superseded non-citable R_on record; repoint them at its bit-identical clean-tree re-take
- **PR #857**: test(flow): key the flow-side file-hasher guard on hashlib too, not just definition names
- **PR #855**: investigate cold-corner failures on sar-logic-functional-gates; move one-hot checks past the discarded first conversion (DR-0046)
- **PR #850**: docs: re-pin ROADMAP to 2026-11-16 main and reconcile Now to it
- **PR #845**: fix(layout): wire run_sar_ctrl_lvs record onto the shared klt_env helpers
- **PR #842**: fix(layout): snap adc_top guard-ring geometry to the 5 nm grid, assert on-grid at write
- **Issue #856** (closed): signoff/reports/: 10 consecutive records carry a byte-identical verdict payload (47 unique of 68)
- **Issue #847** (closed): test(flow): key the flow-side file-hasher guard on hashlib too, not just definition names
- **Issue #844** (closed): Investigate first-measured cold/hot failures on sar-logic-functional-gates (tt_-40c misconverts; nside_cells_df over bound at 3 corners)
- **Issue #839** (closed): layout: snap adc_top top-level geometry to the 5 nm manufacturing grid (*.ongrid.1 under klt 0.8.0)
- **Issue #835** (closed): docs/ROADMAP.md: advance the 2026-11-13 pin and reconcile the Now list to it (the half #818 placed out of scope)
- **Issue #823** (closed): layout/lvs/run_sar_ctrl_lvs.py is a fifth record minter outside the klt_env record plumbing (#795)
- **PR #846**: test(layout): guard layout/ against private hashlib use; hash GDS via klt_env
- **Issue #808** (closed): No anti-drift scan guards the layout/ tree against re-growing its own copy of a klt_env helper
- **PR #840**: docs(layout): adjudicate the klt 0.8.0 DRC --check deltas
- **Issue #797** (closed): Triage the ADC_BLOCK DRC delta under the klt release #652 targets (part of #652)
- **PR #832**: docs(roadmap): replace per-issue label claims with WORK_PLAN.md pointers
- **Issue #818** (closed): docs/ROADMAP.md: the Now section's per-issue label claims perish within hours — cite the live queue instead of enumerating labels
- **PR #843**: evidence(sar-logic-functional-gates): 14/15 scored at 3.30 V under f6eeac7; repairs the 3eed6a0 tip
- **Issue #779** (closed): Re-qualify sar-logic-functional-gates under open_pdks f6eeac7 and repair its supersession tip (part of #753)

### 2026-11-15

- **PR #834**: docs(spec): re-point stale bare-prose DR-0007/DR-0006 citations to records in force
- **Issue #829** (closed): spec/comparator-budget-memo.md cites a stale pre-renumbering DR-0007/DR-0006; its real referents are DR-0015 and DR-0011
- **PR #827**: docs: supersede DR-0007's dedicated-switch topology with DR-0045; annotate note [g] stale provenance
- **Issue #819** (closed): DR-0007's dummy charge-injection compensation is absent from the built acquisition path, with no superseding record
- **PR #826**: fix(layout): derive LVS request documents' own path, not the production one
- **Issue #804** (closed): Candidate LVS requests and reference netlists document the production request path, not their own
- **PR #825**: docs(sim): index the three mc-cdac-mismatch yield-evidence bundles
- **Issue #814** (closed): Decide whether to unify the drifted negative-control prose across the three CDAC yield-evidence bundles
- **PR #824**: docs(power): record what klt 0.8.0's power-spec schema requires of the committed specs
- **Issue #799** (closed): Record what the newer klt power schema requires of the committed power specs (part of #652)
- **PR #806**: refactor: consolidate the four layout/ runners' record plumbing onto klt_env
- **Issue #795** (closed): Consolidate the forked CLI/record-tail plumbing in the four layout/ evidence runners onto klt_env
- **PR #816**: chore(sim): re-baseline evidence-footprint ceilings to the measured state at 362c3ae7
- **Issue #805** (closed): Re-baseline or retire the evidence-footprint ceilings: all three are breached, so check:ci's last step signals nothing
- **PR #822**: docs(layout): adjudicate the klt 0.8.0 LVS and ERC --check deltas
- **Issue #798** (closed): Triage the LVS and ERC --check deltas under the klt release #652 targets (part of #652)
- **PR #813**: refactor(sim): share the klt yield emitter across all four yield-evidence bundles
- **Issue #794** (closed): Collapse four duplicated build_yield_evidence.py emitters onto one shared sim/tools helper
- **PR #815**: docs(sim): lt/xl cost measured >3400 core-s/point; no record reachable
- **Issue #778** (closed): Re-qualify sar-logic-timing-gates-lt and -xl on the regenerated decks under open_pdks f6eeac7 (part of #753)
- **PR #812**: refactor(layout): hoist the control-cell generators' main() onto klt_env
- **Issue #809** (closed): Finish the klt_env hoist: the control-cell generators' main() is a three-way fork that has already drifted
- **PR #796**: docs: roadmap as of 2026-11-13

### 2026-11-14

- **PR #802**: refactor: route every flow-tree file hash through the one shared sha256
- **Issue #801** (closed): Finish #589's hasher consolidation: remove spef_audit.sha256_file and run_extract_parasitics._sha256
- **PR #811**: docs(sim): rank cold-corner ENOB/SFDR distortion candidates by mechanism class
- **Issue #800** (closed): Rank candidate fixes for the cold-corner ENOB/SFDR distortion shortfall (investigation record)
- **PR #803**: refactor(parasitics): drop the zero-caller PMOS-body alias and re-point the docstring at the real guard
- **Issue #793** (closed): Remove _find_pmos_body_nets: dead back-compat alias with zero callers, and the docstring that still cites it
- **PR #788**: refactor: share one check-or-write tail across the extracted-deck generators
- **Issue #780** (closed): Dedupe the check-or-write main() tail copied across six extracted-testbench generators
- **PR #787**: evidence(sim): record #779's fleet refusal and the deck's measured per-point cost

### 2026-11-13

- **PR #791**: refactor: retire the dead --in-path-control positive control
- **Issue #789** (closed): gen_extracted_switch_ron_tb.py --in-path-control raises instead of emitting its positive control
- **PR #790**: fix: decide the body tie from the remediation partition, drop the dead raw probe
- **Issue #784** (closed): Remove the dead raw-body probe from verify_remediation_dc.py and fix its stale body-tie check
- **PR #785**: fix: skip the non-ok deck copy when the log dir is the workdir
- **Issue #783** (closed): bug: --no-write crashes with SameFileError when a batch point does not score ok
- **PR #775**: docs: name the OSU 3.3 V libraries in every ciel enable command
- **Issue #772** (closed): docs(environment-setup §3): the documented `ciel enable` command installs neither the OSU 3.3 V libraries nor mcu7t5v0
- **PR #773**: evidence(sar-logic-timing-gates-ok): 45/45 under f6eeac7, and the batch job-split that made it runnable
- **PR #766**: fix(sim/harness): scope the fleet pin check to members that banked points
- **Issue #760** (closed): sim/harness: a Spot-interrupted member discards every good point in the set as 'toolchain drift'
- **PR #768**: feat(signoff): re-hash the files an attestation envelope records in --check
- **Issue #764** (closed): signoff --check passes with a stale item-9/10 envelope; --regen does not re-attest them
- **PR #767**: test(signoff): fail CI when a testbench inventory's PDK pin drifts from sim/toolchain.json
- **Issue #762** (closed): signoff: add a CI test that the testbench-inventory PDK pin matches sim/toolchain.json
- **PR #763**: docs(spec): cite the standard-cell device by its f6eeac7 name; repair the LVS wrong-width control
- **Issue #757** (closed): Stale 6V-oxide standard-cell references after the f6eeac7 re-pin (tb.json note, DR-0023 evidence, LVS runner regex)
- **Issue #761** (closed): signoff: both testbench inventories still pin the pre-#517 open_pdks revision c6d73a3
- **PR #758**: fix(harness): withhold the Supersedes pointer when no point reached ok
- **Issue #755** (closed): run_corners.py writes a Supersedes pointer even when every point errored, letting a measurement-free record displace a measured one
- **PR #756**: sim(sar-logic): regenerate the gate-level decks under open_pdks f6eeac7 and re-pin T1 item 9
- **Issue #632** (closed): Nightly PDK check failed (sim/selftest.sh stages 2-4)
- **PR #752**: docs(signoff): replace per-re-pin chain narration with id-named row movers
- **Issue #750** (closed): signoff/README.md: prose after the current-record pointer describes an older record
- **PR #751**: docs(DR-0043): record that the deferred power/PEX/signoff re-baseline landed
- **Issue #692** (closed): Re-baseline klt power droop and re-run block PEX sims after the SAR-reserve notch layout (follow-up to #667)
- **PR #747**: sim: re-qualify sar-logic-functional under f6eeac7; wait for batch capacity

### 2026-11-12

- **PR #744**: Bump Repo Skills 0.25.10 -> 0.26.1

### 2026-11-09

- **PR #740**: sim: re-qualify C_u, acquisition-width and V_cm drive sweeps under open_pdks f6eeac7
- **Issue #622** (closed): Re-pin signoff T1 item 8 evidence after dr0014-sampling re-qualification edited characterization-summary.md
- **Issue #616** (closed): Re-qualify dr0019-cu-sweep, acq-leg-width-sweep (x1.1..x2.068), vcm-drive-impedance under open_pdks f6eeac7 (part of #595)

### 2026-11-08

- **PR #737**: sim(comparator-preamp-noise): re-qualify noise grid under f6eeac7 on the batch fleet
- **Issue #609** (closed): Re-qualify comparator-offset-gof/-offset-mc/-preamp-noise records under open_pdks f6eeac7 (part of #593)
- **PR #736**: ci: run the headless check list from package.json only
- **Issue #734** (closed): Collapse duplicated CI check list: package.json check:ci and ci.yml have drifted
- **PR #733**: feat(sim): record platform, ngspice banner and observed front-end mode
- **Issue #468** (closed): sim(harness): record platform, full ngspice banner and ngspice front-end mode in every record (follow-up to #459)

### 2026-11-07

- **PR #730**: Bump Repo Skills 0.25.1 -> 0.25.10

### 2026-11-06

- **PR #693**: layout(adc-top): SAR reserve in top-right notch with L-shaped analog guard ring
- **Issue #667** (closed): layout: place the SAR-logic reserve in or beside the analog core instead of a full-width stacked band
- **Issue #471** (closed): Auditor Capability Request: ngspice >=46 on audit host (installed 42 trips toolchain pin)
- **PR #725**: refactor(sim): share sweep point-loop driver across the three run_sweep.sh scripts
- **Issue #724** (closed): Simplify: share one sweep driver across the three sim run_sweep.sh scripts

### 2026-11-05

- **PR #723**: refactor(sim): share full-PVT campaign driver between vcm and vdd
- **Issue #722** (closed): Consolidate vcm/vdd run_full_pvt.sh campaign drivers (parallel drift: vdd lacks KLT_CMD/SUPERSEDES hooks)
- **PR #718**: feat(sim): re-qualify adc-offset-mc pilot under open_pdks f6eeac7 on the batch fleet
- **PR #717**: feat(sim): 27-point extracted ENOB/SFDR temperature grid; cold corner governs both rows
- **Issue #430** (closed): Establish extracted ENOB/SFDR temperature coverage beyond the hot-only FFT subset
- **PR #714**: feat(sim): re-qualify adc-enob-fft schematic 9-point grid under open_pdks f6eeac7 on the batch fleet
- **PR #715**: feat(sim): re-qualify track-switch sampling and THD on the batch fleet
- **Issue #618** (closed): Re-qualify track-switch-sampling and track-switch-thd under open_pdks f6eeac7 (part of #595; blocked on klt sim control steps)
- **PR #713**: docs(sim): record #430 preflight on 0.9.0 runner refused by fleet vCPU budget
- **PR #711**: feat(sim): re-qualify adc-inl-dnl schematic grid under open_pdks f6eeac7 (batch fleet)
- **PR #704**: feat(sim): re-qualify adc-power grid under open_pdks f6eeac7 (batch fleet)
- **PR #706**: sim: re-qualify four device/comparator experiments under open_pdks f6eeac7 on the batch fleet
- **Issue #601** (closed): Re-qualify cdac-bit-settling, top-plate-cpar, smoke-sar-bias, adc-block-pex records under open_pdks f6eeac7 (part of #593)
- **PR #709**: fix(pex): store adc-block-pex evidence via the artifact store
- **Issue #708** (closed): run_pex_adc_block.py commits raw per-corner PEX output; store it via the artifact store (DR-0041)
- **PR #705**: docs(adc-offset-mc): record passing batch-compatibility gate on rebaked runner

### 2026-11-04

- **PR #702**: docs(sta): record clean-tree re-run of the 0.8.0 gated SPEF qualification
- **PR #701**: docs(sar_ctrl): note the 0.8.0 gated SPEF run and its limits in the macro README
- **PR #698**: feat(sta): pin klt for the extracted-SPEF STA flow and record a 0.8.0 qualification run
- **PR #697**: sim: re-qualify device-comparator-gm-id under open_pdks f6eeac7 (1 of 7)

### 2026-11-01

- **PR #688**: Bump Repo Skills 0.24.7 -> 0.25.1

