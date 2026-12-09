"""Standalone zero-dependency verifier for Space Dealer AS-011 bundle."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from pathlib import Path

PACK = Path(__file__).resolve().parent


def check(cond: bool, msg: str, results: list[tuple[bool, str]]) -> None:
    results.append((bool(cond), msg))
    print(f"[{'PASS' if cond else 'FAIL'}] {msg}")


def main() -> int:
    results: list[tuple[bool, str]] = []
    manifest = json.loads((PACK / "manifest_sha256.json").read_text(encoding="utf-8"))
    bad_hash = []
    for rel, expected in manifest["files"].items():
        p = PACK / rel
        if not p.is_file() or hashlib.sha256(p.read_bytes()).hexdigest() != expected:
            bad_hash.append(rel)
    check(len(bad_hash) == 0, f"SHA-256 manifest verified across {len(manifest['files'])} files", results)

    rec = json.loads((PACK / "data" / "as011_dr4_traps_and_zp_receipt.json").read_text(encoding="utf-8"))
    c = rec["confirmed_exoplanet_hosts_dr3_to_dr4_churn"]
    check(c["total_unique_hosts_with_dr3_id"] == 4495, "Exact 4,495 NEA confirmed exoplanet hosts audited", results)
    check(c["reindexed_missing_exact_dr3_id_hosts"] == 119, "Exact 119 confirmed exoplanet hosts missing DR3 ID in DR4", results)
    check(c["planets_affected_by_id_churn"] == 153, "Exact 153 confirmed planets affected by DR3->DR4 ID churn", results)
    check(c["reindexed_hosts_resolved_within_4as"] == 116, "Exact 116/119 re-indexed hosts resolved within 4 arcsec", results)
    check(c["exact_matched_hosts_with_ruwe_null"] == 334, "Exact 334 exact-matched hosts have gaia_source.ruwe IS NULL", results)
    check(c["null_ruwe_hosts_recovered_in_all_source_astrometry"] == 334, "100% (334/334) recovered in all_source_astrometry", results)
    check(c["null_ruwe_hosts_with_asa_ruwe_gt_1p4"] == 76, "Exact 76 null-RUWE hosts have recovered ASA RUWE > 1.4", results)

    with (PACK / "data" / "dr3_to_dr4_reindexed_confirmed_exoplanet_hosts.csv").open(encoding="utf-8") as fh:
        reidx_rows = list(csv.DictReader(fh))
    check(len(reidx_rows) == 119, "Re-indexed CSV contains exactly 119 rows", results)

    rn = rec["full_table_ruwe_null_census"]
    check(rn["nss_two_body_orbit_total"] == 5901111, "nss_two_body_orbit total = 5,901,111", results)
    check(rn["nss_acceleration_astro_total"] == 3365947, "nss_acceleration_astro total = 3,365,947", results)
    check(rn["nss_multiple_orbits_total"] == 16681 and rn["nss_multiple_orbits_ruwe_null"] == 15270, "nss_multiple_orbits RUWE=NULL exact 15,270/16,681 (91.54%)", results)
    check(rn["gaia_exoplanet_candidates_total"] == 9595 and rn["gaia_exoplanet_candidates_ruwe_null"] == 7228, "gaia_exoplanet_candidates RUWE=NULL exact 7,228/9,595 (75.33%)", results)

    q = rec["quasar_parallax_zero_point_audit"]
    check(q["total_unique_crf_quasars"] == 60000, "Exact 60,000 unique Gaia-CRF DR4 quasars audited", results)
    check(-60.0 < q["overall"]["raw_med_uas"] < -50.0, f"Global raw quasar ZP = {q['overall']['raw_med_uas']} uas", results)

    # Public hygiene check (no private paths or em-dashes in text files)
    banned = ["H:\\Projects", "C:\\Users", "/opt/zkgolf", "\u2014", "AstroCore", "AstroGuard", "Shovel"]
    leaks = []
    for p in [q for q in PACK.rglob("*") if ".git" not in q.parts]:
        if p.is_file() and p.suffix.lower() in (".md", ".json", ".cff", ".py", ".csv") and p.name != "verify_dr4_traps_zp_bundle.py":
            t = p.read_text(encoding="utf-8", errors="ignore")
            for b in banned:
                if b in t:
                    leaks.append((p.name, b))
    check(len(leaks) == 0, f"Public hygiene clean (0 leaks; found {leaks})", results)

    passed = sum(1 for ok, _ in results if ok)
    print(f"SUMMARY: {passed}/{len(results)} PASS")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
