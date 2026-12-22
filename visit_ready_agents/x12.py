"""A simplified X12 5010 subset for the demo: 270 eligibility request, 271 response, 837P claim preview.

Real 270/271 (005010X279A1) and 837P (005010X222A1) files carry many more segments and rules. This module
keeps the segments that matter for the demo, in the real order and element positions, so the agents can be
moved to a clearinghouse sandbox later. Segment terminator "~", element separator "*", composite ":".
"""

from __future__ import annotations

from datetime import date, datetime


def seg(*elements) -> str:
    """One segment, with trailing empty elements removed."""
    parts = ["" if e is None else str(e) for e in elements]
    while parts and parts[-1] == "":
        parts.pop()
    return "*".join(parts) + "~"


def _envelope(body: list[str], kind: str, version: str, sender: str, receiver: str, control: int) -> str:
    now = datetime.now()
    st = [seg("ST", kind, "0001", version)] + body
    st.append(seg("SE", len(st) + 1, "0001"))
    head = [seg("ISA", "00", " " * 10, "00", " " * 10, "ZZ", sender.ljust(15), "ZZ", receiver.ljust(15),
                now.strftime("%y%m%d"), now.strftime("%H%M"), "^", "00501", f"{control:09d}", "0", "T", ":"),
            seg("GS", "HS" if kind == "270" else "HB" if kind == "271" else "HC", sender, receiver,
                now.strftime("%Y%m%d"), now.strftime("%H%M"), control, "X", version)]
    tail = [seg("GE", 1, control), seg("IEA", 1, f"{control:09d}")]
    return "\n".join(head + st + tail)


def segments(text: str) -> list[list[str]]:
    return [s.strip().split("*") for s in text.replace("\n", "").split("~") if s.strip()]


# ---------------------------------------------------------------- 270


def build_270(member_id: str, first: str, last: str, payer: str, payer_id: str, service_type: str,
              service_date: str, trace: str, control: int = 1) -> str:
    d = service_date.replace("-", "")
    body = [seg("BHT", "0022", "13", trace, date.today().strftime("%Y%m%d"), datetime.now().strftime("%H%M")),
            seg("HL", 1, "", 20, 1), seg("NM1", "PR", 2, payer.upper(), "", "", "", "", "PI", payer_id),
            seg("HL", 2, 1, 21, 1), seg("NM1", "1P", 2, "VISIT READY CLINIC", "", "", "", "", "XX", "1000000003"),
            seg("HL", 3, 2, 22, 0), seg("TRN", 1, trace, "9CLINIC001"),
            seg("NM1", "IL", 1, last.upper(), first.upper(), "", "", "", "MI", member_id),
            seg("DTP", "291", "D8", d), seg("EQ", service_type)]
    return _envelope(body, "270", "005010X279A1", "CLINIC01", payer_id, control)


def parse_270(text: str) -> dict:
    out = {}
    for s in segments(text):
        if s[0] == "NM1" and s[1] == "PR":
            out["payer_id"] = s[9] if len(s) > 9 else ""
        elif s[0] == "NM1" and s[1] == "IL":
            out.update(last=s[3], first=s[4] if len(s) > 4 else "", member_id=s[9] if len(s) > 9 else "")
        elif s[0] == "DTP" and s[1] == "291":
            out["service_date"] = f"{s[3][:4]}-{s[3][4:6]}-{s[3][6:8]}"
        elif s[0] == "EQ":
            out["service_type"] = s[1]
        elif s[0] == "TRN":
            out["trace"] = s[2]
    return out


# ---------------------------------------------------------------- 271


def build_271(req: dict, member: dict | None, plan: dict | None, benefit: dict | None, active: bool,
              control: int = 1) -> str:
    """The health plan's answer. `member`/`plan`/`benefit` are None when the member isn't found."""
    stc, payer_id = req["service_type"], req.get("payer_id", "")
    body = [seg("BHT", "0022", "11", req.get("trace", ""), date.today().strftime("%Y%m%d"), datetime.now().strftime("%H%M")),
            seg("HL", 1, "", 20, 1), seg("NM1", "PR", 2, (plan or {}).get("payer", "HEALTH PLAN").upper(), "", "", "", "", "PI", payer_id),
            seg("HL", 2, 1, 21, 1), seg("NM1", "1P", 2, "VISIT READY CLINIC", "", "", "", "", "XX", "1000000003"),
            seg("HL", 3, 2, 22, 0), seg("TRN", 2, req.get("trace", ""), "9CLINIC001"),
            seg("NM1", "IL", 1, req.get("last", ""), req.get("first", ""), "", "", "", "MI", req.get("member_id", ""))]
    if member is None:
        body.append(seg("AAA", "Y", "", "75", "C"))  # 75 = subscriber/insured not found; C = correct and resubmit
    else:
        body.append(seg("DTP", "291", "RD8", member["coverage_start"].replace("-", "") + "-" + member["coverage_end"].replace("-", "")))
        it, name = plan["insurance_type"], plan["plan_name"]
        body.append(seg("EB", "1" if active else "6", "IND", "30", it, name))
        if active:
            remaining = max(float(plan["deductible"]) - float(member["deductible_met"]), 0)
            body.append(seg("EB", "C", "IND", "30", it, "", "23", f"{float(plan['deductible']):.2f}"))
            body.append(seg("EB", "C", "IND", "30", it, "", "29", f"{remaining:.2f}"))
            if benefit and benefit["covered"]:
                auth = "Y" if benefit["pa_required"] else "N"
                body.append(seg("EB", "1", "IND", stc, it, name, "", "", "", "", "", auth, "Y"))
                if benefit["copay_applies"]:
                    body.append(seg("EB", "B", "IND", stc, it, "", "27", f"{float(plan['copay']):.2f}"))
                body.append(seg("EB", "A", "IND", stc, it, "", "", "", f"{float(plan['coinsurance_pct']) / 100:.2f}"))
            else:
                body.append(seg("EB", "I", "IND", stc, it))  # I = non-covered
    return _envelope(body, "271", "005010X279A1", payer_id or "PAYER", "CLINIC01", control)


def parse_271(text: str, service_type: str) -> dict:
    out = {"found": True, "active": False, "plan_name": "", "coverage_start": "", "coverage_end": "",
           "covered": None, "auth_required": False, "in_network": None, "deductible": None,
           "deductible_remaining": None, "copay": None, "coinsurance_pct": None, "errors": []}

    def el(s, i):
        return s[i] if len(s) > i else ""

    for s in segments(text):
        if s[0] == "AAA":
            out["found"] = False
            out["errors"].append({"75": "Subscriber/insured not found", "72": "Invalid member ID"}.get(el(s, 3), el(s, 3)))
        elif s[0] == "DTP" and el(s, 1) == "291" and el(s, 2) == "RD8":
            a, b = el(s, 3).split("-")
            out["coverage_start"], out["coverage_end"] = f"{a[:4]}-{a[4:6]}-{a[6:]}", f"{b[:4]}-{b[4:6]}-{b[6:]}"
        elif s[0] == "EB":
            code, stc = el(s, 1), el(s, 3)
            if stc == "30" and code in ("1", "6"):
                out["active"], out["plan_name"] = code == "1", el(s, 5)
            elif code == "C" and el(s, 6) == "23":
                out["deductible"] = float(el(s, 7))
            elif code == "C" and el(s, 6) == "29":
                out["deductible_remaining"] = float(el(s, 7))
            elif stc == service_type and code == "1":
                out["covered"], out["auth_required"], out["in_network"] = True, el(s, 11) == "Y", el(s, 12) == "Y"
            elif stc == service_type and code == "I":
                out["covered"] = False
            elif stc == service_type and code == "B":
                out["copay"] = float(el(s, 7))
            elif stc == service_type and code == "A":
                out["coinsurance_pct"] = round(float(el(s, 8)) * 100, 2)
    return out


# ---------------------------------------------------------------- 837P preview


def build_837p(claim: dict, control: int = 1) -> str:
    d = claim["service_date"].replace("-", "")
    hi = [("ABK" if i == 0 else "ABF") + ":" + c["code"].replace(".", "") for i, c in enumerate(claim["diagnoses"])]
    body = [seg("BHT", "0019", "00", claim["claim_id"], date.today().strftime("%Y%m%d"), datetime.now().strftime("%H%M"), "CH"),
            seg("NM1", "85", 2, "VISIT READY CLINIC", "", "", "", "", "XX", "1000000003"),
            seg("NM1", "IL", 1, claim["last"], claim["first"], "", "", "", "MI", claim["member_id"]),
            seg("NM1", "PR", 2, claim["payer"].upper(), "", "", "", "", "PI", claim["payer_id"]),
            seg("CLM", claim["claim_id"], f"{claim['total_charge']:.2f}", "", "", "11:B:1", "Y", "A", "Y", "Y")]
    if claim.get("auth_number"):
        body.append(seg("REF", "G1", claim["auth_number"]))
    body.append(seg("HI", *hi))
    body.append(seg("NM1", "82", 1, claim["doctor_last"], claim["doctor_first"], "", "", "", "XX", claim["doctor_npi"]))
    for i, line in enumerate(claim["lines"], 1):
        pointers = ":".join(str(p) for p in range(1, min(len(claim["diagnoses"]), 4) + 1))
        body += [seg("LX", i), seg("SV1", "HC:" + line["cpt"], f"{line['charge']:.2f}", "UN", line["units"], "", "", pointers),
                 seg("DTP", "472", "D8", d)]
    return _envelope(body, "837", "005010X222A1", "CLINIC01", claim["payer_id"], control)
