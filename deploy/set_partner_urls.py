"""Point the clinic at the health plan's hosted HTTPS address before publishing.

The two sites must be on different host names (for example the clinic on GitHub Pages and
the health plan on Netlify or Cloudflare Pages). Run from the repository root:

    python deploy/set_partner_urls.py https://cedar-hollow-plan.netlify.app

then rebuild the clinic's network with the agentify-website skill:

    node ../agentic-web/skills/agentify-website/scripts/build_network.mjs \
        agentic_clinic/agentic_clinic.hocon --manifest agentic_clinic/agent-manifest.json

The health plan's address must be the folder that holds its agent-manifest.json, with no
trailing slash. Run it again with a new address to change it.
"""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FILES = ["agentic_clinic/agentic_clinic.hocon", "agentic_clinic/agent-manifest.json", "agentic_clinic/index.html"]
NETWORK = "cedar_hollow_health_plan"
# Whatever address the files hold now: the local default or an earlier hosted one.
CURRENT = re.compile(r"https?://[A-Za-z0-9.\-\[\]:]+(?=/" + NETWORK + r"\b)|https?://[A-Za-z0-9.\-\[\]:]+(?=/\" id=\"plan-partner-link)")


def main():
    if len(sys.argv) != 2 or not re.fullmatch(r"https://[A-Za-z0-9.\-]+(/[A-Za-z0-9._\-/]*[A-Za-z0-9_\-])?", sys.argv[1]):
        sys.exit(__doc__)
    new = sys.argv[1]
    old = None
    hocon = (ROOT / FILES[0]).read_text()
    match = CURRENT.search(hocon)
    if not match:
        sys.exit("Could not find the current health plan address in the clinic's .hocon.")
    old = match.group(0)
    old_origin = re.match(r"https?://[^/]+", old).group(0)
    new_origin = re.match(r"https://[^/]+", new).group(0)
    for name in FILES:
        path = ROOT / name
        text = path.read_text().replace(old + "/" + NETWORK, new + "/" + NETWORK)
        text = text.replace(f'"{old_origin}"', f'"{new_origin}"')
        text = text.replace(f'href="{old}/"', f'href="{new}/"')
        path.write_text(text)
        print(f"Updated {name}")
    print(f"Health plan: {old} -> {new}. Now rebuild the clinic's network (see above).")


if __name__ == "__main__":
    main()
