# Gaia DR4 migration checks: exoplanet host source_id changes, RUWE stored outside gaia_source for non-single-star solutions, and a quasar parallax zero-point sample (AS-011)

> **Wording revised 9 December 2026.** The title and summary now state what was measured and credit earlier work. Earlier archived versions keep the title they were published under.

**Author:** Sean Russell (Space Dealer, Slop Dealer Research Institute, Perth, WA, Australia)  
**Register ID:** `AS-011` | **Web Paper:** https://slopdealer.com/research/papers/as-011/ | **Date:** 2026-12-06  

## Key Verified Findings

1. **Confirmed Exoplanet Host DR3-to-DR4 `source_id` Churn:** Across all **4,495** unique confirmed exoplanet host stars with Gaia DR3 identifiers in the NASA Exoplanet Archive (covering **6,074** confirmed planets), **119 hosts (2.65%, affecting 153 confirmed planets)** no longer exist under their exact Gaia DR3 `source_id` in `gaiadr4.gaia_source` (including `WASP-11`, `TOI-5624`, `TOI-1855`, `Kepler-84`, `Kepler-398`, `Kepler-399`, `HD 195019`, and `GJ 338 B`). We provide exact DR4 replacement identifiers for **116 / 119** resolved within 4 arcseconds in `data/dr3_to_dr4_reindexed_confirmed_exoplanet_hosts.csv`.
2. **The `gaia_source.ruwe IS NULL` Silent-Deletion Trap:** In Gaia DR4, standard SQL quality cuts such as `WHERE ruwe < 1.4` drop **75.07%** of `gaiadr4.nss_two_body_orbit` (`99.2%` of `Orbital`, `99.9%` of `OrbitalPoorlyConstrained`, `100.0%` of `AstroSpectroSB1` and `AstroSpectroSB2`), **89.42%** of `gaiadr4.nss_acceleration_astro` (`3.37M` rows), **91.54%** of `gaiadr4.nss_multiple_orbits` (`15,270 / 16,681`), **75.33%** of `gaiadr4.gaia_exoplanet_candidates` (`7,228 / 9,595`), and **7.63%** (`334 / 4,376`) of exact-matched confirmed exoplanet hosts. Joining `gaiadr4.all_source_astrometry` recovers single-star RUWE for **334 / 334 (100%)** null-RUWE exoplanet hosts, revealing **76** with true `RUWE > 1.4`.
3. **60,000-Quasar Parallax Zero-Point Sample (five source_id ranges, not all-sky):** Across **60,000** unique Gaia-CRF DR4 quasars (including `1,669` bright `G < 18.5`), the global raw median parallax is **`-55.33 +/- 2.37 uas`**. Subtracting Gaia DR4's official `tentative_parallax_bias` (median `-49.45 uas`) removes most of the offset at `16.5 <= G < 20.5` and intermediate colors (`0.4 <= BP-RP <= 1.0`, residual `-0.5` to `-3.1 uas`), but leaves significant residual under-correction at faint magnitudes (`G >= 20.5`, `N = 24,013`: **`-27.20 +/- 8.37 uas`**, `3.25 sigma`), red colors (`BP-RP >= 1.4`, `N = 8,323`: **`-75.02 +/- 14.35 uas`**, `5.23 sigma`), and high ecliptic latitudes (`|sin beta| >= 0.8`, `N = 23,345`: **`-11.54 +/- 3.25 uas`**, `3.55 sigma`).

## Quick Verification (Zero External Dependencies)

```bash
python verify_dr4_traps_zp_bundle.py
```

## Bundle Contents

- `data/as011_dr4_traps_and_zp_receipt.json` - complete machine-readable audit receipt
- `data/dr3_to_dr4_reindexed_confirmed_exoplanet_hosts.csv` - all 119 confirmed exoplanet hosts missing exact DR3 IDs with 116 resolved DR4 replacements
- `data/dr4_nss_tbo_ruwe_null_exact_5p9M.csv` - exact/5k-sampled `RUWE = NULL` breakdown across all 18 `nss_two_body_orbit` solution classes
- `data/dr4_qso_zp_by_gmag.csv`, `dr4_qso_zp_by_ecl_lat.csv`, `dr4_qso_zp_by_bprp.csv` - 60,000-quasar zero-point tables
- `figures/fig1_dr4_ruwe_null_and_id_churn.png/.pdf` and `figures/fig2_dr4_quasar_zp_60k_map.png/.pdf` - 300-DPI figures
- `scripts/run_as011_dr4_traps_and_zp.py`, `scripts/make_as011_figures.py` - live ESA/ARI TAP audit and plotting scripts
- `verify_dr4_traps_zp_bundle.py`, `manifest_sha256.json` - standalone cryptographic and quantitative verifier

## Acknowledgements

This work uses public data from the European Space Agency mission Gaia, processed by the Gaia Data Processing and Analysis Consortium (DPAC); the NASA Exoplanet Archive. Earlier designations and papers for individual objects are credited in the tables and notes above.
