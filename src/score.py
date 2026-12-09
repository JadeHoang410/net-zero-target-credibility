"""Score each company's near-term scope 1 target against its actual EU ETS emissions.

For a target "cut X% from base year B by target year T", a straight-line path requires a cut of
X * (2025 - B) / (T - B) by 2025 (capped at X once T has passed). We compare that with the
actual change in the company's verified EU ETS emissions between B and 2025.

Status:  Ahead of path  - actual cut at least as large as the straight-line path requires
         Behind path   - emissions fell, but by less than the path requires
         Emissions up  - emissions are higher than in the base year

Also: of the 50 largest EU ETS emitting groups, how many have a target this test can check.
Outputs: outputs/credibility_scores.csv, outputs/company_emissions.csv, outputs/top_emitters_coverage.csv,
         outputs/summary.json, outputs/charts/*.png
"""
import json
import sqlite3
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
from extract_targets import parse  # noqa: E402

OUT = ROOT / "outputs"
CHARTS = OUT / "charts"
CHARTS.mkdir(parents=True, exist_ok=True)
LATEST = 2025
MIN_BASE_KT = 10.0      # ignore companies whose traceable base-year EU emissions are under 10,000 t




def pick_headline(rows):
    """One target per company: the scope-1 target stated first in its target language
    (found by the text parser); if that fails, the largest scope 1 or 1+2 cut."""
    text = rows["full_target_language"].iloc[0]
    pct, base, year, _ = parse(text)
    rows = rows.assign(pct=pd.to_numeric(rows["target_value"].astype(str).str.rstrip("%"), errors="coerce"))
    if pct is not None:
        hit = rows[(rows["pct"].sub(pct).abs() < 0.05) & (rows["base_year"] == base)]
        if len(hit):
            return hit.iloc[0], "text"
    core = rows[rows["scope"].isin(["1", "1+2"])]
    return (core if len(core) else rows).sort_values("pct", ascending=False).iloc[0], "largest cut"


def main():
    con = sqlite3.connect(ROOT / "data" / "netzero.db")
    m = pd.read_sql("SELECT * FROM v_matched", con)
    targets = m.drop(columns=["year", "emissions_t", "installations"]).drop_duplicates()
    em = m[["lei", "year", "emissions_t", "installations"]].drop_duplicates()
    em.to_csv(OUT / "company_emissions.csv", index=False)

    inst = pd.read_sql("""SELECT o.group_lei AS lei, e.registry || e.installation_id AS inst, e.installation_name,
                                 e.year, e.emissions_t
                          FROM emissions e JOIN v_installation_owner o USING (registry, installation_id)""", con)

    def boundary_flag(lei, b):
        """Flag when one plant more than doubled, or appeared, between the base year and 2025 and is
        at least 20% of 2025 emissions: often a change in what the plant's permit covers (for example
        a site taking over a power unit) or a new plant, not a like-for-like rise."""
        d = inst[(inst.lei == lei) & inst.year.isin([b, LATEST])].pivot_table(
            index=["inst", "installation_name"], columns="year", values="emissions_t", aggfunc="sum").fillna(0)
        if LATEST not in d or b not in d:
            return ""
        total = d[LATEST].sum()
        big = d[(d[LATEST] >= 0.2 * total) & (d[LATEST] > 2 * d[b])]
        return "; ".join(big.index.get_level_values(1)) if len(big) else ""

    rows = []
    for lei, g in targets.groupby("lei"):
        t, how = pick_headline(g)
        e = em[em.lei == lei].set_index("year")["emissions_t"]
        b, ty, x = int(t["base_year"]), int(t["target_year"]), t["pct"] / 100
        if b not in e.index or LATEST not in e.index or e[b] < MIN_BASE_KT * 1000 or ty <= b:
            continue
        frac = min(1.0, (LATEST - b) / (ty - b))
        required = x * frac
        actual = 1 - e[LATEST] / e[b]
        avg_recent = e.reindex([LATEST - 1, LATEST]).mean()
        actual_2y = 1 - avg_recent / e[b]
        pace = actual / (LATEST - b) if LATEST > b else np.nan
        status = "Ahead of path" if actual >= required else ("Behind path" if actual >= 0 else "Emissions up")
        rows.append(dict(
            lei=lei, company=t["company_name"], country=t["location"], sector=t["sector"], scope=t["scope"],
            target_pct=x * 100, base_year=b, target_year=ty, headline_from=how,
            base_emissions_kt=e[b] / 1000, latest_emissions_kt=e[LATEST] / 1000,
            installations=int(em[(em.lei == lei) & (em.year == LATEST)]["installations"].iloc[0]),
            required_cut_pct=required * 100, actual_cut_pct=actual * 100, gap_pp=(actual - required) * 100,
            actual_cut_2y_avg_pct=actual_2y * 100,
            status=status,
            status_2y_avg=("Ahead of path" if actual_2y >= required else ("Behind path" if actual_2y >= 0 else "Emissions up")),
            years_to_target_at_current_pace=(x / pace) if pace and pace > 0 else np.nan,
            review_flag=boundary_flag(lei, b),
            target_sentence=parse(t["full_target_language"])[3],
        ))
    s = pd.DataFrame(rows).sort_values("gap_pp")
    s.to_csv(OUT / "credibility_scores.csv", index=False)

    # Coverage of the biggest emitters
    groups = pd.read_sql("""
        SELECT o.group_lei, SUM(e.emissions_t) AS emissions_t
        FROM emissions e JOIN v_installation_owner o USING (registry, installation_id)
        WHERE e.year = 2025 GROUP BY o.group_lei ORDER BY emissions_t DESC LIMIT 50""", con)
    names = pd.read_csv(ROOT / "data" / "raw" / "gleif_registry_index.csv", usecols=["lei", "legal_name"], dtype=str)
    groups = groups.merge(names.drop_duplicates("lei"), left_on="group_lei", right_on="lei", how="left")
    tg = pd.read_sql("SELECT lei, company_name, action, target, type, scope, target_classification_short "
                     "FROM targets", con)
    manual = pd.read_csv(ROOT / "data" / "manual_name_matches.csv")
    manual = dict(zip(manual.group_legal_name, manual.sbti_company_name))

    def cover_row(row):
        r = tg[tg.lei == row.group_lei]
        how = "LEI"
        if r.empty and row.legal_name in manual:
            # Reviewed by hand: some SBTi entries have no LEI, and some plant owners are not linked
            # to their parent in GLEIF. Automatic name matching gave false matches, so only
            # reviewed pairs in data/manual_name_matches.csv are used.
            r = tg[tg.company_name == manual[row.legal_name]]
            how = "name (reviewed)"
        return pd.Series({"sbti_status": cover(r), "matched_by": how if not r.empty else "",
                          "sbti_name": r.company_name.iloc[0] if not r.empty else ""})

    def cover(r):
        if r.empty:
            return "No SBTi entry"
        tr = r[r.action == "Target"]
        if tr.empty:
            return "Commitment only, no validated target"
        nt = tr[tr.target == "Near-term"]
        if ((nt.type == "Absolute") & nt.scope.isin(["1", "1+2", "1+2+3", "1+3"])).any():
            return "Absolute scope 1 target (testable)"
        if (nt.type == "Intensity").any():
            return "Intensity target only (not testable against total emissions)"
        return "Other targets only"
    groups = pd.concat([groups, groups.apply(cover_row, axis=1)], axis=1)
    groups["emissions_mt"] = groups["emissions_t"] / 1e6
    groups[["group_lei", "legal_name", "emissions_mt", "sbti_status", "matched_by", "sbti_name"]].to_csv(
        OUT / "top_emitters_coverage.csv", index=False)
    con.close()

    # Charts
    order = ["Ahead of path", "Behind path", "Emissions up"]
    colors = {"Ahead of path": "#55A868", "Behind path": "#DD8452", "Emissions up": "#C44E52"}
    fig, ax = plt.subplots(figsize=(7, 3.4))
    counts = s["status"].value_counts().reindex(order).fillna(0)
    ax.barh(order[::-1], counts[order[::-1]], color=[colors[k] for k in order[::-1]])
    for i, k in enumerate(order[::-1]):
        ax.text(counts[k] + 0.5, i, f"{int(counts[k])} ({counts[k] / len(s):.0%})", va="center", fontsize=9)
    ax.set_xlabel("Companies")
    ax.set_title(f"{len(s)} companies: EU emissions against their own target path, {LATEST}")
    fig.tight_layout()
    fig.savefig(CHARTS / "status.png", dpi=160)
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(6.5, 5))
    for k in order:
        d = s[s.status == k]
        ax.scatter(d.required_cut_pct, d.actual_cut_pct.clip(-100, 100), s=np.sqrt(d.base_emissions_kt) * 3,
                   alpha=0.7, color=colors[k], label=k)
    lim = [-100, 100]
    ax.plot([0, 100], [0, 100], color="#333", lw=0.8, ls="--")
    ax.axhline(0, color="#999", lw=0.6)
    ax.set_xlim(-2, 80)
    ax.set_ylim(*lim)
    ax.set_xlabel("Cut required by 2025 on a straight-line path (%)")
    ax.set_ylabel("Actual cut in EU ETS emissions since base year (%)")
    ax.set_title("Above the dashed line = on track (bubble size = base-year emissions)")
    ax.legend(frameon=False, fontsize=8)
    fig.tight_layout()
    fig.savefig(CHARTS / "required_vs_actual.png", dpi=160)
    plt.close(fig)

    cov = groups["sbti_status"].value_counts()
    mt = groups.groupby("sbti_status")["emissions_mt"].sum()
    short = {"No SBTi entry": "No SBTi target or commitment",
             "Intensity target only (not testable against total emissions)": "Intensity target only",
             "Absolute scope 1 target (testable)": "Absolute target (testable)",
             "Commitment only, no validated target": "Commitment only"}
    fig, ax = plt.subplots(figsize=(8.5, 3.4))
    labels = [short[k] for k in cov.index[::-1]]
    ax.barh(labels, cov.values[::-1], color="#4C72B0")
    for i, k in enumerate(cov.index[::-1]):
        ax.text(cov[k] + 0.4, i, f"{cov[k]} groups, {mt[k]:.0f} Mt CO2", va="center", fontsize=9)
    ax.set_xlim(0, cov.max() * 1.45)
    ax.set_xlabel("Groups among the 50 largest EU ETS emitters in 2025")
    ax.set_title("Which of the 50 biggest emitters have a target that can be checked?")
    fig.tight_layout()
    fig.savefig(CHARTS / "top50_coverage.png", dpi=160)
    plt.close(fig)

    w = s.base_emissions_kt
    summary = dict(
        companies_scored=len(s), status_counts=s["status"].value_counts().to_dict(),
        status_counts_2y_avg=s["status_2y_avg"].value_counts().to_dict(),
        emissions_weighted_share={k: float(w[s.status == k].sum() / w.sum()) for k in order},
        median_gap_pp=float(s.gap_pp.median()),
        flagged_for_review=s[s.review_flag != ""][["company", "status", "review_flag"]].to_dict("records"), headline_from=s.headline_from.value_counts().to_dict(),
        latest_emissions_mt=float(s.latest_emissions_kt.sum() / 1000),
        top50_coverage=cov.to_dict(),
        top50_emissions_mt_by_status=groups.groupby("sbti_status")["emissions_mt"].sum().round(1).to_dict(),
    )
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2, default=float))
    print(json.dumps(summary, indent=2, default=float))
    pd.set_option("display.width", 220)
    print(s[["company", "sector", "target_pct", "base_year", "target_year", "base_emissions_kt",
             "latest_emissions_kt", "required_cut_pct", "actual_cut_pct", "gap_pp", "status"]].round(1).head(15).to_string(index=False))
    print(s.sort_values("base_emissions_kt", ascending=False)[["company", "required_cut_pct", "actual_cut_pct", "status"]].round(1).head(15).to_string(index=False))
    print(groups[["legal_name", "emissions_mt", "sbti_status"]].round(1).head(20).to_string(index=False))


if __name__ == "__main__":
    main()
