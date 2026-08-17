
import json, collections

def pct(n,d):
    return round(100*n/d,1) if d else 0

def build_analysis(results,verification):
    n=len(results)
    def counts(field):
        c=collections.Counter()
        for r in results:
            for v in str(r.get(field,"Unknown")).split(","):
                c[v.strip()]+=1
        return c
    auth=counts("auth_method"); api=counts("api_surface"); access=collections.Counter(r.get("access","Unknown") for r in results)
    cats=collections.defaultdict(list)
    for r in results: cats[r["category"]].append(r)
    cat_summary={}
    for cat,rows in cats.items():
        cat_summary[cat]={
            "apps":len(rows),
            "self_serve":sum(r.get("access")=="Self-serve" for r in rows),
            "gated":sum(r.get("access")=="Gated" for r in rows),
            "likely_buildable":sum("Likely buildable"==r.get("buildability") for r in rows)
        }
    blockers=collections.Counter(r.get("main_blocker","None detected") for r in results)
    easy=[r["app"] for r in results if r.get("buildability")=="Likely buildable"]
    analysis={
        "n":n,
        "headline":f"{pct(access['Self-serve'],n)}% of the first-pass set was classified self-serve; {pct(access['Gated'],n)}% gated and {pct(access['Unknown'],n)}% unclear.",
        "auth":auth,"api_surface":api,"access":access,"blockers":blockers,
        "mcp_count":sum(bool(r.get("mcp")) for r in results),
        "easy_wins":easy[:20],"category_summary":cat_summary,
        "verification":verification
    }
    json.dump(analysis,open("data/analysis.json","w",encoding="utf-8"),indent=2,ensure_ascii=False)
    return analysis
