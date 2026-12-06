"""Generate 2 publication-grade 300-DPI figures for AS-011 (Gaia DR4 Pipeline Traps & 60,000-Quasar Parallax Zero-Point Audit).
Strict public editorial hygiene: zero internal codenames, zero em-dashes.
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HUNT_DIR = Path(__file__).resolve().parent.parent / "data"
PLOT_DIR = HUNT_DIR / "plots"
PLOT_DIR.mkdir(parents=True, exist_ok=True)

plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 10,
    "axes.titlesize": 11.2,
    "axes.titleweight": "bold",
    "axes.labelsize": 10.2,
    "axes.spines.top": False,
    "axes.spines.right": False,
    "savefig.dpi": 300,
    "figure.facecolor": "white",
    "axes.facecolor": "white",
})


def make_fig1() -> None:
    rec = json.loads((HUNT_DIR / "as011_dr4_traps_and_zp_receipt.json").read_text(encoding="utf-8"))
    tbo = pd.read_csv(HUNT_DIR / "dr4_nss_tbo_ruwe_null_exact_5p9M.csv")
    asa = pd.read_csv(HUNT_DIR / "cache" / "nea_hosts_null_ruwe_asa.csv")
    c = rec["confirmed_exoplanet_hosts_dr3_to_dr4_churn"]
    rn = rec["full_table_ruwe_null_census"]

    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13.8, 5.8), gridspec_kw={"width_ratios": [1.18, 1.0]})

    # Panel A: RUWE = NULL rate across major DR4 tables & top NSS solution classes
    rows_plot = []
    # Top 7 solution types by count from nss_two_body_orbit
    for _, r in tbo.head(7).iterrows():
        rows_plot.append((f"nss_tbo: {r['solution_type']}\n(N={int(r['n_tot']):,})", float(r["ruwe_null_pct"]), "#C0392B" if float(r["ruwe_null_pct"]) >= 50 else "#2874A6"))
    rows_plot.append((f"nss_acceleration_astro\n(N={rn['nss_acceleration_astro_total']:,})", float(rn["nss_acceleration_astro_ruwe_null_pct"]), "#A93226"))
    rows_plot.append((f"nss_multiple_orbits\n(N={rn['nss_multiple_orbits_total']:,})", float(rn["nss_multiple_orbits_ruwe_null_pct"]), "#922B21"))
    rows_plot.append((f"gaia_exoplanet_candidates\n(N={rn['gaia_exoplanet_candidates_total']:,})", float(rn["gaia_exoplanet_candidates_ruwe_null_pct"]), "#D35400"))
    rows_plot.append((f"NEA confirmed planet hosts\n(N={c['exact_dr3_id_found_in_dr4']:,})", float(c["exact_matched_hosts_ruwe_null_pct"]), "#138D75"))

    rows_plot.sort(key=lambda x: x[1])
    y = np.arange(len(rows_plot))
    bars = ax1.barh(y, [x[1] for x in rows_plot], color=[x[2] for x in rows_plot], height=0.68, alpha=0.92)
    ax1.set_yticks(y)
    ax1.set_yticklabels([x[0] for x in rows_plot], fontsize=8.3)
    ax1.set_xlim(0, 114)
    ax1.set_xlabel("Fraction With gaia_source.ruwe IS NULL (%)")
    ax1.set_title("A. Silent Deletion Trap: gaia_source.ruwe IS NULL in Gaia DR4")
    ax1.grid(True, axis="x", alpha=0.22, lw=0.7)
    for bar, (_, pct, _) in zip(bars, rows_plot):
        ax1.text(pct + 1.4, bar.get_y() + bar.get_height() / 2.0, f"{pct:.1f}%", va="center", ha="left", fontsize=8.6, fontweight="bold", color="#1C2833")

    # Panel B: Recovered all_source_astrometry.ruwe for the 334 confirmed exoplanet hosts with gaia_source.ruwe IS NULL
    ruwe_vals = pd.to_numeric(asa["ruwe"], errors="coerce").dropna().to_numpy()
    clipped = np.clip(ruwe_vals, 0.5, 10.0)
    bins = np.linspace(0.5, 10.0, 32)
    ax2.hist(clipped, bins=bins, color="#2874A6", edgecolor="white", alpha=0.88, lw=0.6)
    ax2.axvline(1.4, color="#C0392B", ls="--", lw=1.6, label="Classic RUWE = 1.4 threshold")
    ax2.axvline(float(np.median(ruwe_vals)), color="#138D75", ls="-", lw=1.6, label=f"Recovered median = {np.median(ruwe_vals):.2f}")
    ax2.set_xlabel("Recovered all_source_astrometry.ruwe (clipped at 10)")
    ax2.set_ylabel("Confirmed Exoplanet Host Stars")
    ax2.set_title(f"B. Recovery of {len(ruwe_vals)} Null-RUWE Confirmed Hosts (ASA)")
    ax2.grid(True, alpha=0.22, lw=0.7)
    ax2.legend(loc="upper right", fontsize=8.6, frameon=True, facecolor="white", framealpha=0.94)

    n_gt14 = int((ruwe_vals > 1.4).sum())
    n_le14 = int((ruwe_vals <= 1.4).sum())
    box_txt = (
        f"Confirmed Exoplanet Host DR3 -> DR4 Audit:\n"
        f"Total NEA hosts with DR3 ID: {c['total_unique_hosts_with_dr3_id']:,} ({c['total_confirmed_planets_covered']:,} planets)\n"
        f"Missing exact DR3 ID in DR4: {c['reindexed_missing_exact_dr3_id_hosts']} hosts ({c['reindexed_hosts_pct']:.2f}%, {c['planets_affected_by_id_churn']} planets)\n"
        f"Resolved in DR4 within 4\": {c['reindexed_hosts_resolved_within_4as']} / {c['reindexed_missing_exact_dr3_id_hosts']}\n"
        f"Null-RUWE hosts recovered in ASA: {len(ruwe_vals)} ({n_gt14} > 1.4, {n_le14} <= 1.4)"
    )
    ax2.text(
        0.97, 0.68, box_txt, transform=ax2.transAxes, ha="right", va="top", fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.4", facecolor="#FEF9E7", edgecolor="#B7950B", lw=0.9),
    )

    fig.tight_layout(pad=1.5)
    fig.savefig(PLOT_DIR / "fig1_dr4_ruwe_null_and_id_churn.png", dpi=300)
    fig.savefig(PLOT_DIR / "fig1_dr4_ruwe_null_and_id_churn.pdf")
    plt.close(fig)
    print("Saved fig1_dr4_ruwe_null_and_id_churn.png/.pdf", flush=True)


def make_fig2() -> None:
    rec = json.loads((HUNT_DIR / "as011_dr4_traps_and_zp_receipt.json").read_text(encoding="utf-8"))
    mag_df = pd.read_csv(HUNT_DIR / "dr4_qso_zp_by_gmag.csv")
    ecl_df = pd.read_csv(HUNT_DIR / "dr4_qso_zp_by_ecl_lat.csv")
    col_df = pd.read_csv(HUNT_DIR / "dr4_qso_zp_by_bprp.csv")
    ov = rec["quasar_parallax_zero_point_audit"]["overall"]
    n_tot = rec["quasar_parallax_zero_point_audit"]["total_unique_crf_quasars"]

    fig, axes = plt.subplots(1, 3, figsize=(14.5, 4.9), gridspec_kw={"width_ratios": [1.35, 1.0, 1.0]})

    # Panel A: By G magnitude
    ax = axes[0]
    m_ok = mag_df[mag_df["n"] >= 30].copy()
    gx = 0.5 * (m_ok["g_min"] + m_ok["g_max"])
    ax.axhline(0.0, color="#2C3E50", ls="--", lw=1.0, alpha=0.7)
    ax.errorbar(gx, m_ok["raw_med_uas"], yerr=m_ok["raw_se_uas"], fmt="o-", color="#C0392B", lw=1.6, ms=5.5, capsize=3, label="Raw DR4 parallax median")
    ax.errorbar(gx, m_ok["resid_med_uas"], yerr=m_ok["resid_se_uas"], fmt="s-", color="#138D75", lw=1.7, ms=5.5, capsize=3, label="Residual (plx - tentative_bias)")
    ax.set_xlabel("Gaia G Magnitude")
    ax.set_ylabel("Median Quasar Parallax / Residual (uas)")
    ax.set_title(f"A. Magnitude Profile (N = {n_tot:,} Gaia-CRF QSOs)")
    ax.set_ylim(-102, 28)
    ax.grid(True, alpha=0.22, lw=0.7)
    ax.legend(loc="lower left", fontsize=8.3, frameon=True, facecolor="white", framealpha=0.94)
    ax.text(
        0.97, 0.96,
        f"Global raw median: {ov['raw_med_uas']:.2f} +/- {ov['raw_se_uas']:.2f} uas\n"
        f"Global residual: {ov['resid_med_uas']:+.2f} +/- {ov['resid_se_uas']:.2f} uas",
        transform=ax.transAxes, ha="right", va="top", fontsize=8.3,
        bbox=dict(boxstyle="round,pad=0.35", facecolor="#E8F8F5", edgecolor="#138D75", lw=0.85),
    )

    # Panel B: By |sin(ecl_lat)|
    ax = axes[1]
    e_ok = ecl_df[ecl_df["n"] >= 30].copy()
    ex = 0.5 * (e_ok["sinb_min"] + e_ok["sinb_max"])
    ax.axhline(0.0, color="#2C3E50", ls="--", lw=1.0, alpha=0.7)
    ax.errorbar(ex, e_ok["raw_med_uas"], yerr=e_ok["raw_se_uas"], fmt="o-", color="#C0392B", lw=1.5, ms=5.5, capsize=3, label="Raw parallax")
    ax.errorbar(ex, e_ok["resid_med_uas"], yerr=e_ok["resid_se_uas"], fmt="s-", color="#138D75", lw=1.7, ms=5.5, capsize=3, label="Corrected residual")
    ax.set_xlabel("|sin(Ecliptic Latitude)|")
    ax.set_ylabel("Median Parallax / Residual (uas)")
    ax.set_title("B. Ecliptic Latitude Dependence")
    ax.set_ylim(-102, 28)
    ax.grid(True, alpha=0.22, lw=0.7)
    ax.legend(loc="upper left", fontsize=8.2, frameon=True, facecolor="white", framealpha=0.94)

    # Panel C: By BP-RP color
    ax = axes[2]
    c_ok = col_df[col_df["n"] >= 30].copy()
    cx = 0.5 * (c_ok["bprp_min"] + c_ok["bprp_max"])
    ax.axhline(0.0, color="#2C3E50", ls="--", lw=1.0, alpha=0.7)
    ax.errorbar(cx, c_ok["raw_med_uas"], yerr=c_ok["raw_se_uas"], fmt="o-", color="#C0392B", lw=1.5, ms=5.5, capsize=3, label="Raw parallax")
    ax.errorbar(cx, c_ok["resid_med_uas"], yerr=c_ok["resid_se_uas"], fmt="s-", color="#138D75", lw=1.7, ms=5.5, capsize=3, label="Corrected residual")
    ax.set_xlabel("Gaia BP - RP Color (mag)")
    ax.set_ylabel("Median Parallax / Residual (uas)")
    ax.set_title("C. Color Dependence")
    ax.set_ylim(-102, 28)
    ax.grid(True, alpha=0.22, lw=0.7)
    ax.legend(loc="upper right", fontsize=8.2, frameon=True, facecolor="white", framealpha=0.94)

    fig.tight_layout(pad=1.4)
    fig.savefig(PLOT_DIR / "fig2_dr4_quasar_zp_60k_map.png", dpi=300)
    fig.savefig(PLOT_DIR / "fig2_dr4_quasar_zp_60k_map.pdf")
    plt.close(fig)
    print("Saved fig2_dr4_quasar_zp_60k_map.png/.pdf", flush=True)


if __name__ == "__main__":
    make_fig1()
    make_fig2()
