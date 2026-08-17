
import json, random, os
from researcher import evidence, classify, clean

def verify_one(row):
    pages=evidence(row)
    text="\n".join(p["text"]+" "+p.get("snippet","") for p in pages)
    fresh=classify(text)
    checks={
        "auth_method": row["auth_method"]!="Unknown" and any(x.strip() in fresh["auth_method"] for x in row["auth_method"].split(",")),
        "access": row["access"]=="Unknown" or fresh["access"]=="Unknown" or row["access"]==fresh["access"],
        "api_surface": row["api_surface"]=="Unknown" or fresh["api_surface"]=="Unknown" or any(x.strip() in fresh["api_surface"] for x in row["api_surface"].split(",")),
        "mcp": row["mcp"]==fresh["mcp"],
    }
    score=sum(checks.values())/len(checks)
    return {"id":row["id"],"app":row["app"],"checks":checks,"auto_score":round(score,3),
            "fresh_auth":fresh["auth_method"],"fresh_access":fresh["access"],
            "fresh_api_surface":fresh["api_surface"],"fresh_mcp":fresh["mcp"],
            "fresh_evidence_urls":[p["url"] for p in pages[:5]],
            "human_status":"PENDING"}

def run_verification(results,sample_size=20):
    if not results: return {"sample_size":0,"checks":[],"auto_accuracy":None}
    random.seed(42)
    sample=random.sample(results,min(sample_size,len(results)))
    checks=[]
    for i,row in enumerate(sample,1):
        print(f"[verify {i}/{len(sample)}] {row['app']}")
        checks.append(verify_one(row))
    acc=sum(x["auto_score"] for x in checks)/len(checks) if checks else None
    out={"sample_size":len(checks),"checks":checks,"auto_accuracy":round(acc,3) if acc is not None else None,
         "human_accuracy":None,"human_notes":"Open data/human_review.csv, mark PASS/FAIL after opening the evidence URLs, then rerun report."}
    json.dump(out,open("data/verification.json","w",encoding="utf-8"),indent=2,ensure_ascii=False)
    return out
