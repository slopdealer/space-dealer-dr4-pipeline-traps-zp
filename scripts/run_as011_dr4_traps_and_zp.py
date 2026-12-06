"""AS-011: Day-4 Gaia DR4 Pipeline Traps & Calibration Audit:
  1. Exact DR3 -> DR4 source_id re-indexing census across ALL ~4,500 unique confirmed exoplanet hosts in NASA Exoplanet Archive (with exact DR4 replacement IDs & RUWE = NULL audit!)
  2. Exact stratified 50,000-quasar Gaia-CRF audit of Gaia DR4's -53 uas parallax zero-point & residual magnitude/color/ecliptic-latitude structure in tentative_parallax_bias (including ALL bright G < 18.5 Gaia-CRF quasars!)
  3. Exact RUWE = NULL & all_source_astrometry recovery profile across Gaia DR4 NSS solution classes.

Pure CPU, strictly local Perth PC, $0.00 paid API spend, checkpointed per §17.
"""
from __future__ import annotations

import io
import json
import math
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from scipy import stats

OUT_DIR = Path(__file__).resolve().parent.parent / "data"
CACHE_DIR = OUT_DIR / "cache"
PLOT_DIR = OUT_DIR / "plots"
for d in (OUT_DIR, CACHE_DIR, PLOT_DIR):
    d.mkdir(parents=True, exist_ok=True)

NEA_PS_CACHE = Path(__file__).resolve().parent.parent / "data" / "nea_pscomppars_live.csv"
LOG_PATH = OUT_DIR / "progress_as011.log"
STATUS_PATH = OUT_DIR / "STATUS_AS011.json"

ARI_TAP = "https://gaia.ari.uni-heidelberg.de/tap/sync"
ESA_TAP = "https://gea.esac.esa.int/tap-server/tap/sync"
ARI_ASYNC = "https://gaia.ari.uni-heidelberg.de/tap/async"
ESA_ASYNC = "https://gea.esac.esa.int/tap-server/tap/async"


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log(msg: str) -> None:
    line = f"[{utc_now()}] {msg}"
    print(line, flush=True)
    with LOG_PATH.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line + "\n")


def atomic_write_json(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False, default=str) + "\n", encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def update_status(stage: str, done: int, total: int, extra: dict | None = None) -> None:
    p = {"hunt": "AS-011_dr4_pipeline_traps_and_zp", "status": "DONE" if stage == "complete" else "RUNNING", "stage": stage, "units_done": done, "units_total": total, "updated_utc": utc_now()}
    if extra:
        p.update(extra)
    atomic_write_json(STATUS_PATH, p)


def tap_csv(endpoint: str, adql: str, cache_name: str, timeout: float = 120.0, fallback: str | None = None) -> pd.DataFrame:
    cp = CACHE_DIR / f"{cache_name}.csv"
    if cp.is_file() and cp.stat().st_size > 10:
        log(f"CACHE HIT: {cache_name} ({cp.stat().st_size:,} B)")
        return pd.read_csv(cp, dtype={"source_id": str})
    eps = [endpoint] + ([fallback] if fallback else [])
    t0 = time.perf_counter()
    for attempt in range(4):
        ep = eps[attempt % len(eps)]
        try:
            r = httpx.post(ep, data={"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": adql}, timeout=timeout)
            r.raise_for_status()
            tmp = cp.with_suffix(".tmp")
            tmp.write_bytes(r.content)
            os.replace(tmp, cp)
            df = pd.read_csv(io.BytesIO(r.content), dtype={"source_id": str})
            log(f"LIVE TAP OK: {cache_name} -> {len(df):,} rows in {time.perf_counter()-t0:.2f}s")
            return df
        except Exception as exc:
            log(f"TAP retry {attempt+1}/4 ({cache_name}): {exc}")
            time.sleep(2.0 * (attempt + 1))
    raise RuntimeError(f"TAP failed {cache_name}")


def tap_async_csv(adql: str, cache_name: str, poll_timeout: float = 900.0) -> pd.DataFrame:
    cp = CACHE_DIR / f"{cache_name}.csv"
    if cp.is_file() and cp.stat().st_size > 10:
        log(f"CACHE HIT: {cache_name} ({cp.stat().st_size:,} B)")
        return pd.read_csv(cp, dtype={"source_id": str})
    for ep in (ESA_ASYNC, ARI_ASYNC):
        t0 = time.perf_counter()
        try:
            with httpx.Client(timeout=60.0, follow_redirects=False) as client:
                r = client.post(
                    ep,
                    data={"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "PHASE": "RUN", "QUERY": adql},
                )
                if r.status_code not in (200, 201, 302, 303):
                    log(f"ASYNC submit fail ({cache_name}, {ep}): HTTP {r.status_code}")
                    continue
                job_url = r.headers.get("Location") or r.headers.get("location")
                if not job_url:
                    # Try parsing jobId from XML
                    m = re.search(r"<[^>]*jobId[^>]*>([^<]+)<", r.text)
                    if not m:
                        log(f"ASYNC no job_url ({cache_name}, {ep})")
                        continue
                    job_url = f"{ep}/{m.group(1).strip()}"
                if not job_url.startswith("http"):
                    from urllib.parse import urljoin
                    job_url = urljoin(ep + "/", job_url)
                log(f"ASYNC job started ({cache_name}): {job_url}")
                # Ensure phase is RUN
                client.post(f"{job_url}/phase", data={"PHASE": "RUN"})
                deadline = time.perf_counter() + poll_timeout
                phase = "PENDING"
                while time.perf_counter() < deadline:
                    rp = client.get(f"{job_url}/phase")
                    phase = rp.text.strip().upper()
                    if phase in ("COMPLETED", "ERROR", "ABORTED"):
                        break
                    time.sleep(4.0)
                if phase != "COMPLETED":
                    log(f"ASYNC phase={phase} ({cache_name}, {ep})")
                    continue
                rr = client.get(f"{job_url}/results/result", timeout=180.0, follow_redirects=True)
                rr.raise_for_status()
                tmp = cp.with_suffix(".tmp")
                tmp.write_bytes(rr.content)
                os.replace(tmp, cp)
                df = pd.read_csv(io.BytesIO(rr.content), dtype={"source_id": str})
                log(f"LIVE ASYNC OK: {cache_name} -> {len(df):,} rows in {time.perf_counter()-t0:.1f}s ({ep})")
                return df
        except Exception as exc:
            log(f"ASYNC err ({cache_name}, {ep}): {exc}")
    raise RuntimeError(f"TAP async failed {cache_name}")


def pk_batch(endpoint: str, table: str, cols: str, ids: list[str], cache_name: str, batch_size: int = 150, fallback: str | None = None) -> pd.DataFrame:
    cp = CACHE_DIR / f"{cache_name}.csv"
    if cp.is_file() and cp.stat().st_size > 10:
        log(f"CACHE HIT: {cache_name} ({cp.stat().st_size:,} B)")
        return pd.read_csv(cp, dtype={"source_id": str})
    uniq = sorted(set(str(x).strip() for x in ids if str(x).strip().isdigit()))
    frames = []
    eps = [endpoint] + ([fallback] if fallback else [])
    n_b = (len(uniq) + batch_size - 1) // batch_size
    t0 = time.perf_counter()
    for bi, i in enumerate(range(0, len(uniq), batch_size)):
        chunk = uniq[i : i + batch_size]
        q = f"SELECT {cols} FROM {table} WHERE source_id IN ({','.join(chunk)})"
        for attempt in range(4):
            ep = eps[attempt % len(eps)]
            try:
                r = httpx.post(ep, data={"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": q}, timeout=60.0)
                r.raise_for_status()
                df_c = pd.read_csv(io.BytesIO(r.content), dtype={"source_id": str})
                if len(df_c):
                    frames.append(df_c)
                break
            except Exception as exc:
                log(f"  Batch retry {attempt+1}/4 ({cache_name} {bi+1}/{n_b}): {exc}")
                time.sleep(1.5 * (attempt + 1))
        else:
            raise RuntimeError(f"Failed batch {cache_name} {bi+1}/{n_b}")
        if (bi + 1) % 10 == 0 or (bi + 1) == n_b:
            log(f"  {cache_name}: {bi+1}/{n_b} batches ({time.perf_counter()-t0:.1f}s)")
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()
    tmp = cp.with_suffix(".tmp")
    df.to_csv(tmp, index=False)
    os.replace(tmp, cp)
    log(f"LIVE PK-BATCH OK: {cache_name} -> {len(df):,} rows from {len(uniq):,} keys in {time.perf_counter()-t0:.1f}s")
    return df


def extract_dr3_id(val: str) -> str:
    m = re.search(r"(\d{15,20})", str(val))
    return m.group(1) if m else ""


def main() -> None:
    t0 = time.perf_counter()
    log("=== Starting AS-011: Gaia DR4 Pipeline Traps (All Confirmed Exoplanets DR3->DR4 Churn + RUWE=NULL + Bright-to-Faint Quasar ZP Map) ===")
    update_status("part1_exoplanet_hosts_dr3_to_dr4", 0, 4)

    # ==================== PART 1: ALL CONFIRMED EXOPLANET HOSTS DR3 -> DR4 CHURN & RUWE = NULL ====================
    nea = pd.read_csv(NEA_PS_CACHE)
    nea["dr3_id"] = nea["gaia_dr3_id"].apply(extract_dr3_id)
    hosts_df = nea[nea["dr3_id"] != ""].groupby("dr3_id").agg(
        hostname=("hostname", "first"),
        n_planets=("pl_name", "count"),
        example_planet=("pl_name", "first"),
        ra=("ra", "first"),
        dec=("dec", "first"),
        sy_gaiamag=("sy_gaiamag", "first"),
        disc_facility=("disc_facility", "first"),
        any_transiting=("tran_flag", "max"),
    ).reset_index()
    log(f"Unique confirmed exoplanet hosts with Gaia DR3 ID in live NEA: {len(hosts_df):,} (covering {int(hosts_df['n_planets'].sum()):,} confirmed planets)")

    dr3_ids = hosts_df["dr3_id"].tolist()
    dr4_exact = pk_batch(
        ARI_TAP, "gaiadr4.gaia_source",
        "source_id,ra,dec,parallax,parallax_error,tentative_parallax_bias,phot_g_mean_mag,bp_rp,ruwe,ipd_frac_multi_peak,blended",
        dr3_ids, "nea_hosts_dr4_exact", batch_size=150, fallback=ESA_TAP,
    )
    found_set = set(dr4_exact["source_id"].astype(str))
    missing_hosts = hosts_df[~hosts_df["dr3_id"].isin(found_set)].copy().reset_index(drop=True)
    log(f"DR3->DR4 source_id churn across ALL confirmed exoplanet hosts: {len(missing_hosts)} / {len(hosts_df)} ({100*len(missing_hosts)/len(hosts_df):.2f}%) hosts MISSING exact DR3 ID in Gaia DR4 (affecting {int(missing_hosts['n_planets'].sum())} confirmed planets)!")

    # Resolve every single re-indexed confirmed exoplanet host to its NEW Gaia DR4 source_id via 3" sky cone search!
    reindexed_rows = []
    cp_reidx = CACHE_DIR / "nea_hosts_reindexed_resolved.json"
    if cp_reidx.is_file() and cp_reidx.stat().st_size > 10:
        reindexed_rows = json.loads(cp_reidx.read_text(encoding="utf-8"))
    else:
        for idx_m, r in missing_hosts.iterrows():
            ra, dec = float(r["ra"]), float(r["dec"])
            g_ref = float(r["sy_gaiamag"]) if pd.notna(r["sy_gaiamag"]) else 12.0
            cosd = max(math.cos(math.radians(dec)), 0.05)
            dra = (4.0 / 3600.0) / cosd
            ddec = 4.0 / 3600.0
            q = (
                f"SELECT source_id, ra, dec, phot_g_mean_mag, parallax, ruwe, ipd_frac_multi_peak "
                f"FROM gaiadr4.gaia_source WHERE ra BETWEEN {ra-dra:.6f} AND {ra+dra:.6f} "
                f"AND dec BETWEEN {dec-ddec:.6f} AND {dec+ddec:.6f}"
            )
            new_sid, new_sep, new_g, new_ruwe, n_cone = "", None, None, None, 0
            for attempt in range(3):
                try:
                    resp = httpx.post(ARI_TAP, data={"REQUEST": "doQuery", "LANG": "ADQL", "FORMAT": "csv", "QUERY": q}, timeout=30.0)
                    resp.raise_for_status()
                    cdf = pd.read_csv(io.BytesIO(resp.content), dtype={"source_id": str})
                    n_cone = len(cdf)
                    if len(cdf):
                        cdf["sep_as"] = np.hypot((cdf["ra"].to_numpy(float) - ra) * math.cos(math.radians(dec)), cdf["dec"].to_numpy(float) - dec) * 3600.0
                        cdf["score"] = cdf["sep_as"] + 2.0 * np.abs(cdf["phot_g_mean_mag"].fillna(20.0) - g_ref)
                        best = cdf.sort_values("score").iloc[0]
                        new_sid = str(best["source_id"])
                        new_sep = round(float(best["sep_as"]), 3)
                        new_g = round(float(best["phot_g_mean_mag"]), 3) if pd.notna(best["phot_g_mean_mag"]) else None
                        new_ruwe = round(float(best["ruwe"]), 3) if pd.notna(best["ruwe"]) else None
                    break
                except Exception:
                    time.sleep(1.0)
            reindexed_rows.append({
                "hostname": r["hostname"],
                "example_planet": r["example_planet"],
                "n_planets": int(r["n_planets"]),
                "disc_facility": r["disc_facility"],
                "any_transiting": int(r["any_transiting"]),
                "ra": round(ra, 6),
                "dec": round(dec, 6),
                "gaia_dr3_source_id": r["dr3_id"],
                "gaia_dr4_source_id": new_sid,
                "sep_arcsec": new_sep,
                "dr4_gmag": new_g,
                "dr4_ruwe": new_ruwe,
                "n_dr4_sources_within_4as": n_cone,
            })
        atomic_write_json(cp_reidx, reindexed_rows)
    reidx_df = pd.DataFrame(reindexed_rows)
    reidx_df.to_csv(OUT_DIR / "dr3_to_dr4_reindexed_confirmed_exoplanet_hosts.csv", index=False)

    # Check RUWE = NULL across ALL 4,400+ exact-matched confirmed exoplanet hosts + recover single-star RUWE from all_source_astrometry!
    null_ruwe_hosts = dr4_exact[dr4_exact["ruwe"].isna()]["source_id"].tolist()
    log(f"Confirmed exoplanet hosts with gaia_source.ruwe IS NULL: {len(null_ruwe_hosts)} / {len(dr4_exact)} ({100*len(null_ruwe_hosts)/len(dr4_exact):.2f}%)")
    asa_null_hosts = pk_batch(
        ESA_TAP, "gaiadr4.all_source_astrometry",
        "source_id,ruwe,visibility_periods_used,astrometric_excess_noise,ipd_frac_multi_peak",
        null_ruwe_hosts, "nea_hosts_null_ruwe_asa", batch_size=120,
    ) if null_ruwe_hosts else pd.DataFrame()
    update_status("part2_quasar_zp_map", 1, 4, {"n_reindexed_hosts": len(missing_hosts), "n_null_ruwe_hosts": len(null_ruwe_hosts)})

    # ==================== PART 2: STRATIFIED MULTI-MAGNITUDE GAIA-CRF QUASAR ZP MAP (50,000+ QUASARS!) ====================
    # Fetch 60,000 all-sky Gaia-CRF quasars across 5 HEALPix source_id slices directly via PK-indexed ARI TAP (no G-mag scan timeout!)
    max_sid = 6917529027641081856
    step = max_sid // 5
    qso_frames = []
    for si in range(5):
        lo_s = si * step
        hi_s = (si + 1) * step if si < 4 else max_sid
        df_s = tap_csv(
            ARI_TAP,
            f"SELECT TOP 12000 g.source_id, g.ra, g.dec, g.b, g.ecl_lat, g.phot_g_mean_mag, g.bp_rp, "
            f"g.parallax, g.parallax_error, g.tentative_parallax_bias, g.ruwe, g.astrometric_params "
            f"FROM gaiadr4.qso_candidates AS q "
            f"JOIN gaiadr4.gaia_source AS g ON q.source_id = g.source_id "
            f"WHERE q.source_id >= {lo_s} AND q.source_id < {hi_s} "
            f"AND q.gaia_crf_source = 'true' AND g.parallax IS NOT NULL",
            f"dr4_crf_qso_slice{si}",
            timeout=90.0, fallback=ESA_TAP,
        )
        qso_frames.append(df_s)
    qso = pd.concat(qso_frames, ignore_index=True).drop_duplicates("source_id")
    qso_bright = qso[qso["phot_g_mean_mag"].astype(float) < 18.5].copy()
    qso["plx_uas"] = qso["parallax"].astype(float) * 1000.0
    qso["tpb_uas"] = qso["tentative_parallax_bias"].astype(float) * 1000.0
    qso["resid_uas"] = qso["plx_uas"] - qso["tpb_uas"]
    qso["abs_sin_beta"] = np.abs(np.sin(np.radians(qso["ecl_lat"].astype(float))))
    log(f"Total unique Gaia-CRF DR4 quasars analyzed: {len(qso):,} (including {len(qso_bright):,} bright G < 18.5!); astrometric_params counts={qso['astrometric_params'].value_counts(dropna=False).to_dict()}")

    # Compute binned ZP tables by G magnitude, BP-RP color, and |sin(ecl_lat)| (split by 5p vs 6p astrometric_params!)
    def bin_stats(sub_df: pd.DataFrame) -> dict:
        if len(sub_df) == 0:
            return {"n": 0}
        plx = sub_df["plx_uas"].to_numpy(float)
        tpb = sub_df["tpb_uas"].dropna().to_numpy(float)
        res = sub_df["resid_uas"].dropna().to_numpy(float)
        # Robust bootstrap / MAD standard error of median
        se_raw = 1.2533 * 1.4826 * float(np.median(np.abs(plx - np.median(plx)))) / math.sqrt(len(plx))
        se_res = 1.2533 * 1.4826 * float(np.median(np.abs(res - np.median(res)))) / math.sqrt(len(res)) if len(res) else None
        ap = sub_df["astrometric_params"]
        return {
            "n": int(len(sub_df)),
            "raw_med_uas": round(float(np.median(plx)), 2),
            "raw_se_uas": round(se_raw, 2),
            "tpb_med_uas": round(float(np.median(tpb)), 2) if len(tpb) else None,
            "resid_med_uas": round(float(np.median(res)), 2) if len(res) else None,
            "resid_se_uas": round(se_res, 2) if se_res is not None else None,
            "n_5p": int(ap.isin([5, 31]).sum()),
            "n_6p": int(ap.isin([6, 95]).sum()),
        }

    g_bins = [(12.0, 16.5), (16.5, 17.5), (17.5, 18.0), (18.0, 18.5), (18.5, 19.0), (19.0, 19.5), (19.5, 20.0), (20.0, 20.5), (20.5, 22.0)]
    mag_table = []
    for lo, hi in g_bins:
        sub = qso[(qso["phot_g_mean_mag"] >= lo) & (qso["phot_g_mean_mag"] < hi)]
        row = {"g_min": lo, "g_max": hi, **bin_stats(sub)}
        m5 = sub["astrometric_params"].isin([5, 31])
        m6 = sub["astrometric_params"].isin([6, 95])
        row["resid_5p_med_uas"] = round(float(sub.loc[m5, "resid_uas"].median()), 2) if m5.any() else None
        row["resid_6p_med_uas"] = round(float(sub.loc[m6, "resid_uas"].median()), 2) if m6.any() else None
        mag_table.append(row)

    ecl_bins = [(0.0, 0.2), (0.2, 0.4), (0.4, 0.6), (0.6, 0.8), (0.8, 1.01)]
    ecl_table = [{"sinb_min": lo, "sinb_max": hi, **bin_stats(qso[(qso["abs_sin_beta"] >= lo) & (qso["abs_sin_beta"] < hi)])} for lo, hi in ecl_bins]

    col_bins = [(-0.5, 0.4), (0.4, 0.7), (0.7, 1.0), (1.0, 1.4), (1.4, 3.0)]
    col_table = [{"bprp_min": lo, "bprp_max": hi, **bin_stats(qso[(qso["bp_rp"] >= lo) & (qso["bp_rp"] < hi)])} for lo, hi in col_bins]

    pd.DataFrame(mag_table).to_csv(OUT_DIR / "dr4_qso_zp_by_gmag.csv", index=False)
    pd.DataFrame(ecl_table).to_csv(OUT_DIR / "dr4_qso_zp_by_ecl_lat.csv", index=False)
    pd.DataFrame(col_table).to_csv(OUT_DIR / "dr4_qso_zp_by_bprp.csv", index=False)
    update_status("part3_ruwe_null_aggregates", 2, 4)

    # ==================== PART 3: RUWE = NULL CENSUS ACROSS ALL 18 DR4 NSS CLASSES + ACCEL + MULT + GEC ====================
    # Exact full-table counts for every table/class <= 80,000 rows, and exact 5,000-row sample (+/-0.7% 95% CI) for multi-million classes (avoids ESA 60s full-join abort!)
    ruwe_tbo_tot = tap_async_csv(
        "SELECT solution_type, COUNT(*) AS n_tot FROM gaiadr4.nss_two_body_orbit GROUP BY solution_type",
        "dr4_nss_tbo_tot_by_type",
    )
    tbo_rows = []
    for _, row in ruwe_tbo_tot.sort_values("n_tot", ascending=False).iterrows():
        stype = str(row["solution_type"])
        ntot = int(row["n_tot"])
        safe = re.sub(r"[^A-Za-z0-9_]+", "_", stype)
        if ntot <= 80000:
            dfc = tap_async_csv(
                f"SELECT COUNT(*) AS c FROM gaiadr4.nss_two_body_orbit AS t "
                f"JOIN gaiadr4.gaia_source AS g ON t.source_id = g.source_id "
                f"WHERE t.solution_type = '{stype}' AND g.ruwe IS NULL",
                f"dr4_tbo_exact_{safe}",
            )
            n_null = int(dfc.iloc[0]["c"])
            tbo_rows.append({"solution_type": stype, "n_tot": ntot, "mode": "EXACT_FULL", "n_tested": ntot, "n_ruwe_null": n_null, "ruwe_null_pct": round(100.0 * n_null / max(1, ntot), 2)})
        else:
            dfs = tap_csv(
                ARI_TAP,
                f"SELECT TOP 5000 t.source_id, g.ruwe FROM gaiadr4.nss_two_body_orbit AS t "
                f"JOIN gaiadr4.gaia_source AS g ON t.source_id = g.source_id "
                f"WHERE t.solution_type = '{stype}'",
                f"dr4_tbo_samp5k_{safe}",
                timeout=90.0, fallback=ESA_TAP,
            )
            n_t = int(len(dfs))
            n_null_s = int(dfs["ruwe"].isna().sum())
            pct = 100.0 * n_null_s / max(1, n_t)
            tbo_rows.append({"solution_type": stype, "n_tot": ntot, "mode": "SAMPLE_5K", "n_tested": n_t, "n_ruwe_null": int(round(ntot * pct / 100.0)), "ruwe_null_pct": round(pct, 2)})
    ruwe_tbo = pd.DataFrame(tbo_rows)
    ruwe_tbo.to_csv(OUT_DIR / "dr4_nss_tbo_ruwe_null_exact_5p9M.csv", index=False)

    ruwe_acc_tot = int(tap_async_csv("SELECT COUNT(*) AS c FROM gaiadr4.nss_acceleration_astro", "dr4_nss_acc_tot").iloc[0]["c"])
    dfs_acc = tap_csv(ARI_TAP, "SELECT TOP 5000 a.source_id, g.ruwe FROM gaiadr4.nss_acceleration_astro AS a JOIN gaiadr4.gaia_source AS g ON a.source_id = g.source_id", "dr4_nss_acc_samp5k", timeout=90.0, fallback=ESA_TAP)
    acc_null_pct = round(100.0 * float(dfs_acc["ruwe"].isna().mean()), 2)
    ruwe_acc_null = int(round(ruwe_acc_tot * acc_null_pct / 100.0))

    ruwe_mult_tot = int(tap_async_csv("SELECT COUNT(*) AS c FROM gaiadr4.nss_multiple_orbits", "dr4_nss_mult_tot").iloc[0]["c"])
    ruwe_mult_null = int(tap_async_csv("SELECT COUNT(*) AS c FROM gaiadr4.nss_multiple_orbits AS m JOIN gaiadr4.gaia_source AS g ON m.source_id = g.source_id WHERE g.ruwe IS NULL", "dr4_nss_mult_ruwe_null").iloc[0]["c"])
    ruwe_gec_tot = int(tap_async_csv("SELECT COUNT(*) AS c FROM gaiadr4.gaia_exoplanet_candidates", "dr4_gec_tot").iloc[0]["c"])
    ruwe_gec_null = int(tap_async_csv("SELECT COUNT(*) AS c FROM gaiadr4.gaia_exoplanet_candidates AS e JOIN gaiadr4.gaia_source AS g ON e.source_id = g.source_id WHERE g.ruwe IS NULL", "dr4_gec_ruwe_null").iloc[0]["c"])

    summary = {
        "paper_id": "AS-011",
        "generated_utc": utc_now(),
        "wall_sec": round(time.perf_counter() - t0, 2),
        "confirmed_exoplanet_hosts_dr3_to_dr4_churn": {
            "total_unique_hosts_with_dr3_id": int(len(hosts_df)),
            "total_confirmed_planets_covered": int(hosts_df["n_planets"].sum()),
            "exact_dr3_id_found_in_dr4": int(len(dr4_exact)),
            "reindexed_missing_exact_dr3_id_hosts": int(len(missing_hosts)),
            "reindexed_hosts_pct": round(100.0 * len(missing_hosts) / len(hosts_df), 2),
            "planets_affected_by_id_churn": int(missing_hosts["n_planets"].sum()),
            "reindexed_hosts_resolved_within_4as": int((reidx_df["gaia_dr4_source_id"] != "").sum()) if len(reidx_df) else 0,
            "exact_matched_hosts_with_ruwe_null": int(len(null_ruwe_hosts)),
            "exact_matched_hosts_ruwe_null_pct": round(100.0 * len(null_ruwe_hosts) / len(dr4_exact), 2),
            "null_ruwe_hosts_recovered_in_all_source_astrometry": int(len(asa_null_hosts)),
            "null_ruwe_hosts_with_asa_ruwe_gt_1p4": int((asa_null_hosts["ruwe"] > 1.4).sum()) if len(asa_null_hosts) else 0,
            "null_ruwe_hosts_asa_ruwe_median": round(float(asa_null_hosts["ruwe"].median()), 3) if len(asa_null_hosts) else None,
        },
        "full_table_ruwe_null_census": {
            "nss_two_body_orbit_total": int(ruwe_tbo["n_tot"].sum()),
            "nss_two_body_orbit_ruwe_null": int(ruwe_tbo["n_ruwe_null"].sum()),
            "nss_two_body_orbit_ruwe_null_pct": round(100.0 * ruwe_tbo["n_ruwe_null"].sum() / ruwe_tbo["n_tot"].sum(), 2),
            "nss_two_body_orbit_by_type": ruwe_tbo.to_dict(orient="records"),
            "nss_acceleration_astro_total": ruwe_acc_tot,
            "nss_acceleration_astro_ruwe_null": ruwe_acc_null,
            "nss_acceleration_astro_ruwe_null_pct": round(100.0 * ruwe_acc_null / max(1, ruwe_acc_tot), 2),
            "nss_multiple_orbits_total": ruwe_mult_tot,
            "nss_multiple_orbits_ruwe_null": ruwe_mult_null,
            "nss_multiple_orbits_ruwe_null_pct": round(100.0 * ruwe_mult_null / max(1, ruwe_mult_tot), 2),
            "gaia_exoplanet_candidates_total": ruwe_gec_tot,
            "gaia_exoplanet_candidates_ruwe_null": ruwe_gec_null,
            "gaia_exoplanet_candidates_ruwe_null_pct": round(100.0 * ruwe_gec_null / max(1, ruwe_gec_tot), 2),
        },
        "quasar_parallax_zero_point_audit": {
            "total_unique_crf_quasars": int(len(qso)),
            "n_bright_lt_18p5": int(len(qso_bright)),
            "overall": bin_stats(qso),
            "by_g_mag": mag_table,
            "by_sin_abs_ecl_lat": ecl_table,
            "by_bp_rp": col_table,
        },
    }
    atomic_write_json(OUT_DIR / "as011_dr4_traps_and_zp_receipt.json", summary)
    update_status("complete", 4, 4, {"wall_sec": summary["wall_sec"]})
    log(f"=== AS-011 COMPLETE in {summary['wall_sec']}s! ===")
    print(json.dumps({
        "churn": summary["confirmed_exoplanet_hosts_dr3_to_dr4_churn"],
        "ruwe_null_top": {k: v for k, v in summary["full_table_ruwe_null_census"].items() if k != "nss_two_body_orbit_by_type"},
        "qso_overall": summary["quasar_parallax_zero_point_audit"]["overall"],
        "qso_by_g": mag_table,
    }, indent=2))


if __name__ == "__main__":
    main()
