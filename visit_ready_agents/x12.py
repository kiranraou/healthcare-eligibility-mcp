"""A simplified X12 5010 subset: batch 270 eligibility requests, batch 271 responses, 837P claim preview.

Real 270/271 (005010X279A1) and 837P (005010X222A1) files carry more segments and rules. This module keeps
the segments that matter, in the real order and element positions, so the agents can later be pointed at a
clearinghouse. Segment terminator "~", element separator "*", composite ":".
One 270 file per payer holds many subscribers (one HL 22 loop each), the way clinics send overnight batches.
"""

from __future__ import annotations

from datetime import date, datetime

AAA_REASONS = {
    "42": "Payer unable to respond now",
    "62": "Date of service not within the allowed inquiry period",
    "71": "Birth date does not match the payer's records",
    "72": "Invalid or missing member ID",
    "73": "Invalid or missing subscriber name",
    "75": "Subscriber not found",
}


def seg(*elements) -> str:
    parts = ["" if e is None else str(e) for e in elements]
    while parts and parts[-1] == "":
        parts.pop()
    return "*".join(parts) + "~"


def segments(text: str) -> list[list[str]]:
    return [s.strip().split("*") for s in text.replace("\n", "").split("~") if s.strip()]


def _envelope(body: list[str], kind: str, version: str, sender: str, receiver: str, control: int) -> str:
    now = datetime.now()
    st = [seg("ST", kind, "0001", version)] + body
    st.append(seg("SE", len(st) + 1, "0001"))
    fg = {"270": "HS", "271": "HB", "837": "HC"}[kind]
    head = [seg("ISA", "00", " " * 10, "00", " " * 10, "ZZ", sender.ljust(15), "ZZ", receiver.ljust(15),
                now.strftime("%y%m%d"), now.strftime("%H%M"), "^", "00501", f"{control:09d}", "0", "T", ":"),
            seg("GS", fg, sender, receiver, now.strftime("%Y%m%d"), now.strftime("%H%M"), control, "X", version)]
    return "\n".join(head + st + [seg("GE", 1, control), seg("IEA", 1, f"{control:09d}")])


CLINIC = {"npi": "1000000003", "last": "CAREFLOW CLINIC", "first": ""}


def _header(bht_purpose: str, ref: str, payer: str, payer_id: str) -> list[str]:
    return [seg("BHT", "0022", bht_purpose, ref, date.today().strftime("%Y%m%d"), datetime.now().strftime("%H%M")),
            seg("HL", 1, "", 20, 1), seg("NM1", "PR", 2, payer.upper(), "", "", "", "", "PI", payer_id)]


def _provider(p: dict | None) -> dict:
    return p if p and p.get("npi") else CLINIC


def _by_provider(items: list, providers: list[dict]) -> list[tuple[dict, list]]:
    """Group subscribers under their rendering provider (2000B/2100B: one HL 21 per provider NPI)."""
    groups: dict[str, tuple[dict, list]] = {}
    for item, prov in zip(items, providers):
        prov = _provider(prov)
        groups.setdefault(prov["npi"], (prov, []))[1].append(item)
    return list(groups.values())


def _receiver(hl: int, p: dict) -> list[str]:
    person = p is not CLINIC and p.get("first")
    return [seg("HL", hl, 1, 21, 1), seg("NM1", "1P", 1 if person else 2, p["last"].upper(), p.get("first", "").upper(),
                                          "", "", "", "XX", p["npi"])]


def _d8(iso: str) -> str:
    return iso.replace("-", "")


def _iso(d8: str) -> str:
    return f"{d8[:4]}-{d8[4:6]}-{d8[6:8]}"


# ---------------------------------------------------------------- 270


def build_270(requests: list[dict], payer: str, payer_id: str, batch_ref: str, control: int = 1) -> str:
    """requests: trace, member_id, first, last, dob, service_date, service_type, and the booked doctor as
    provider {npi, last, first}. Each doctor is an information receiver (NM1*1P with NPI) and their patients sit under it."""
    body, hl = _header("13", batch_ref, payer, payer_id), 1
    for prov, reqs in _by_provider(requests, [r.get("provider") for r in requests]):
        hl += 1
        body += _receiver(hl, prov)
        parent = hl
        for r in reqs:
            hl += 1
            body += [seg("HL", hl, parent, 22, 0), seg("TRN", 1, r["trace"], "9CLINIC001"),
                     seg("NM1", "IL", 1, r["last"].upper(), r["first"].upper(), "", "", "", "MI", r["member_id"]),
                     seg("DMG", "D8", _d8(r["dob"])), seg("DTP", "291", "D8", _d8(r["service_date"])), seg("EQ", r["service_type"])]
    return _envelope(body, "270", "005010X279A1", "CLINIC01", payer_id, control)


def parse_270(text: str) -> dict:
    out, cur, prov = {"payer_id": "", "subscribers": []}, None, None
    for s in segments(text):
        if s[0] == "NM1" and s[1] == "PR":
            out["payer_id"] = s[9] if len(s) > 9 else ""
        elif s[0] == "NM1" and s[1] == "1P":
            prov, cur = {"npi": s[9] if len(s) > 9 else "", "last": s[3], "first": s[4] if len(s) > 4 else ""}, None
        elif s[0] == "HL" and len(s) > 3 and s[3] == "22":
            cur = {"provider": prov}
            out["subscribers"].append(cur)
        elif cur is None:
            continue
        elif s[0] == "TRN":
            cur["trace"] = s[2]
        elif s[0] == "NM1" and s[1] == "IL":
            cur.update(last=s[3], first=s[4] if len(s) > 4 else "", member_id=s[9] if len(s) > 9 else "")
        elif s[0] == "DMG":
            cur["dob"] = _iso(s[2])
        elif s[0] == "DTP" and s[1] == "291":
            cur["service_date"] = _iso(s[3])
        elif s[0] == "EQ":
            cur["service_type"] = s[1]
    return out


# ---------------------------------------------------------------- 271


def subscriber_271(req: dict, reject: str = "", member: dict | None = None, plan: dict | None = None,
                   benefit: dict | None = None, active: bool = False, in_network: bool = True, pcp: dict | None = None) -> list[str]:
    """The 2100C/2110C segments for one subscriber. `reject` is an AAA reason code.
    in_network: is the requesting provider in this plan's network (EB12). pcp: the plan's PCP for the member (loop 2120C)."""
    stc = req["service_type"]
    out = [seg("TRN", 2, req["trace"], "9CLINIC001"),
           seg("NM1", "IL", 1, req.get("last", ""), req.get("first", ""), "", "", "", "MI", req.get("member_id", ""))]
    if reject:
        return out + [seg("AAA", "Y", "", reject, "C")]
    it, name = plan["insurance_type"], plan["plan_name"]
    out.append(seg("DMG", "D8", _d8(member["dob"])))
    out.append(seg("DTP", "291", "RD8", _d8(member["coverage_start"]) + "-" + _d8(member["coverage_end"])))
    out.append(seg("EB", "1" if active else "6", "IND", "30", it, name))
    if pcp:
        out += [seg("LS", "2120"), seg("NM1", "P3", 1, pcp["last"].upper(), pcp["first"].upper(), "", "", "", "XX", pcp["npi"]),
                seg("LE", "2120")]
    if active:
        remaining = max(float(plan["deductible"]) - float(member["deductible_met"]), 0)
        out.append(seg("EB", "C", "IND", "30", it, "", "23", f"{float(plan['deductible']):.2f}"))
        out.append(seg("EB", "C", "IND", "30", it, "", "29", f"{remaining:.2f}"))
        if benefit and benefit["covered"]:
            out.append(seg("EB", "1", "IND", stc, it, name, "", "", "", "", "", "Y" if benefit["pa_required"] else "N",
                           "Y" if in_network else "N"))
            if benefit["copay_applies"]:
                out.append(seg("EB", "B", "IND", stc, it, "", "27", f"{float(plan['copay']):.2f}"))
            out.append(seg("EB", "A", "IND", stc, it, "", "", "", f"{float(plan['coinsurance_pct']) / 100:.2f}"))
        else:
            out.append(seg("EB", "I", "IND", stc, it))
    return out


def build_271(subscriber_blocks: list[list[str]], payer: str, payer_id: str, batch_ref: str, control: int = 1,
              providers: list[dict] | None = None) -> str:
    """providers: the information receiver each block answers, echoed from the 270 (defaults to the clinic)."""
    body, hl = _header("11", batch_ref, payer, payer_id), 1
    for prov, blocks in _by_provider(subscriber_blocks, providers or [None] * len(subscriber_blocks)):
        hl += 1
        body += _receiver(hl, prov)
        parent = hl
        for block in blocks:
            hl += 1
            body += [seg("HL", hl, parent, 22, 0)] + block
    return _envelope(body, "271", "005010X279A1", payer_id, "CLINIC01", control)


def _blank_result() -> dict:
    return {"found": True, "rejected": False, "reject_code": "", "reject_reason": "", "active": False, "plan_name": "",
            "coverage_start": "", "coverage_end": "", "covered": None, "auth_required": False, "in_network": None,
            "pcp_npi": "", "pcp_name": "",
            "deductible": None, "deductible_remaining": None, "copay": None, "coinsurance_pct": None}


def parse_271(text: str) -> dict[str, dict]:
    """Results keyed by trace number."""
    results, cur = {}, None
    for s in segments(text):
        el = (lambda i: s[i] if len(s) > i else "")
        if s[0] == "HL" and el(3) == "22":
            cur = _blank_result()
        elif cur is None:
            continue
        elif s[0] == "TRN":
            results[el(2)] = cur
        elif s[0] == "AAA":
            cur.update(rejected=True, found=el(3) not in ("75", "72"), reject_code=el(3), reject_reason=AAA_REASONS.get(el(3), el(3)))
        elif s[0] == "NM1" and el(1) == "P3":
            cur["pcp_npi"], cur["pcp_name"] = el(9), f"{el(4)} {el(3)}".strip().title()
        elif s[0] == "DTP" and el(1) == "291" and el(2) == "RD8":
            a, b = el(3).split("-")
            cur["coverage_start"], cur["coverage_end"] = _iso(a), _iso(b)
        elif s[0] == "EB":
            code, stc = el(1), el(3)
            if stc == "30" and code in ("1", "6"):
                cur["active"], cur["plan_name"] = code == "1", el(5)
            elif code == "C" and el(6) == "23":
                cur["deductible"] = float(el(7))
            elif code == "C" and el(6) == "29":
                cur["deductible_remaining"] = float(el(7))
            elif stc != "30" and code == "1":
                cur["covered"], cur["auth_required"], cur["in_network"] = True, el(11) == "Y", el(12) == "Y"
            elif stc != "30" and code == "I":
                cur["covered"] = False
            elif stc != "30" and code == "B":
                cur["copay"] = float(el(7))
            elif stc != "30" and code == "A":
                cur["coinsurance_pct"] = round(float(el(8)) * 100, 2)
    return results


# ---------------------------------------------------------------- 837P preview


def build_837p(claim: dict, control: int = 1) -> str:
    d = _d8(claim["service_date"])
    hi = [("ABK" if i == 0 else "ABF") + ":" + c["code"].replace(".", "") for i, c in enumerate(claim["diagnoses"])]
    body = [seg("BHT", "0019", "00", claim["claim_id"], date.today().strftime("%Y%m%d"), datetime.now().strftime("%H%M"), "CH"),
            seg("NM1", "85", 2, "CAREFLOW CLINIC", "", "", "", "", "XX", "1000000003"),
            seg("NM1", "IL", 1, claim["last"], claim["first"], "", "", "", "MI", claim["member_id"]),
            seg("NM1", "PR", 2, claim["payer"].upper(), "", "", "", "", "PI", claim["payer_id"]),
            seg("CLM", claim["claim_id"], f"{claim['total_charge']:.2f}", "", "", "11:B:1", "Y", "A", "Y", "Y")]
    if claim.get("auth_number"):
        body.append(seg("REF", "G1", claim["auth_number"]))
    if hi:
        body.append(seg("HI", *hi))
    body.append(seg("NM1", "82", 1, claim["doctor_last"], claim["doctor_first"], "", "", "", "XX", claim["doctor_npi"]))
    pointers = ":".join(str(p) for p in range(1, min(len(claim["diagnoses"]), 4) + 1))
    for i, line in enumerate(claim["lines"], 1):
        body += [seg("LX", i), seg("SV1", "HC:" + line["cpt"], f"{line['charge']:.2f}", "UN", line["units"], "", "", pointers),
                 seg("DTP", "472", "D8", d)]
    return _envelope(body, "837", "005010X222A1", "CLINIC01", claim["payer_id"], control)
