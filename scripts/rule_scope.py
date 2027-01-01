"""Narrow service rules before merging them, then audit the published scopes."""
from pathlib import Path
import sys

from rule_warnings import warn


def entries(path):
    for line in Path(path).read_text().splitlines():
        if not line or line.startswith(("#", ";")) or "," not in line:
            continue
        kind, value, *_ = line.split(",")
        yield kind, value.lower().rstrip("."), line


def parents(host):
    labels = host.split(".")
    return (".".join(labels[i:]) for i in range(len(labels)))


class Domains:
    def __init__(self, path):
        self.exact = set()
        self.suffix = set()
        for kind, value, _ in entries(path):
            if kind == "DOMAIN":
                self.exact.add(value)
            elif kind == "DOMAIN-SUFFIX":
                self.suffix.add(value)
        self.all = self.exact | self.suffix

    def matches(self, host):
        return host in self.exact or any(p in self.suffix for p in parents(host))


def within(host, roots):
    return any(p in roots for p in parents(host))


# Disney's corporate feed includes parks, shops, studios and unrelated networks.
DISNEY_STREAMING = set("""
    disneyplus.com disney-plus.net disneyaccount.com disneystreaming.com
    disneysubscription.com streamingdisney.net disneyredirects.com
    bamgrid.com bamtech.net dssedge.com dssott.com watchdisneyfe.com
    disney-portal.my.onetrust.com cdn.registerdisney.go.com cdn.unid.go.com
    hotstar.com hotstar-cdn.net hotstar-labs.com hotstarext.com hsprepack.akamaized.net
    starott.com starplus.com
""".split())
OTHER_BYTE_PRODUCTS = set("""
    trae.ai trae-api-sg.mchost.guru marscode.com capcut.com capcutapi.com
    capcutapi.us capcutcdn-us.com capcutstatic.com snssdk.com
""".split())
NON_RETAIL = set("""
    amazon-adsystem.com ebayads.com ebayads.net ebayadvertising.cn ebayadvertising.com
    adcommerce.cn adcommerce.tv bluekai.com awscloud.com awstrust.com
    amazonaws.com amazonaws.com.cn cloudfront.net
""".split())
APPLE_BROAD = {"apple.com", "icloud.com", "cdn-apple.com", "aaplimg.com",
               "apple-mapkit.com", "digicert.com", "push-apple.com.akadns.net"}


def narrow(name, keep):
    path = Path(f"meta/{name}.list")
    lines = [line for kind, value, line in entries(path) if keep(kind, value)]
    if not lines:
        raise ValueError(f"{name}: no rules left after filtering")
    path.write_text("\n".join(lines) + "\n")


def filter_services():
    # Run before media/proxy aggregate their inputs and before CIDR merging.
    narrow("private", lambda k, v: not (k == "IP-CIDR" and v == "17.0.0.0/8"))
    narrow("disney", lambda k, v:
           (k in {"DOMAIN", "DOMAIN-SUFFIX"} and within(v, DISNEY_STREAMING))
           or (k == "PROCESS-NAME" and v == "com.disney.disneyplus"))
    narrow("tiktok", lambda k, v: not within(v, OTHER_BYTE_PRODUCTS)
           and not (k == "DOMAIN-KEYWORD" and v in {"tiktok", "tiktokcdn"}))

    direct = Domains("meta/apple-cn.list")
    direct_parents = {p for d in direct.all for p in parents(d)}
    narrow("apple-proxy", lambda k, v:
           k in {"DOMAIN", "DOMAIN-SUFFIX", "USER-AGENT"}
           and v not in APPLE_BROAD and v not in {"apple.comscoreresearch.com", "com.apple.trustd*"}
           and not direct.matches(v)
           and not (k == "DOMAIN-SUFFIX" and v in direct_parents))

    # Shared AWS IPs, wildcard domains and video app rules cannot identify retail.
    aws = Domains("download/surge/AWS.list")
    ads = Domains("meta/adrules.list")
    narrow("ecommerce", lambda k, v: k in {"DOMAIN", "DOMAIN-SUFFIX"}
           and not aws.matches(v) and not ads.matches(v) and not within(v, NON_RETAIL))


def filter_proxy():
    # Brand substrings match unrelated sites such as suningmail.com and bookxnote.com.
    unsafe = set("""
        1drv amazon facebook github gmail google huobi microsoft okx sci-hub
        tiktok tiktokcdn whatsapp youtube
    """.split())
    for name in ("gfw", "proxy", "crypto"):
        narrow(name, lambda k, v: not (
            (k == "DOMAIN-KEYWORD" and v in unsafe)
            or (k == "IP-CIDR" and v == "17.0.0.0/8")
            or (k == "DOMAIN-SUFFIX" and v in APPLE_BROAD | {"snssdk.com"})
        ))


def audit():
    def report(label, hits):
        if hits:
            warn(f"{label} ({len(hits)}): " + ", ".join(sorted(hits)[:8]))

    def domains(name):
        return Domains(f"meta/{name}.list")

    cn, apple, proxy = domains("cn"), domains("apple-cn"), domains("apple-proxy")
    # Recheck direct inputs under fallback TLDs, ignoring explicit exclusions.
    tlds = {d for name in ("proxy", "tld-proxy") for d in domains(name).suffix if "." not in d}
    exclusions = Domains("tmp_remove.list")
    exclusions.suffix -= tlds
    report("cn missing direct sites under fallback TLDs", {
        d for d in Domains("cn.list").all if d.rsplit(".", 1)[-1] in tlds
        and not cn.matches(d) and not exclusions.matches(d)
    })
    report("apple-cn / apple-proxy", {d for d in apple.all if proxy.matches(d)}
           | {d for d in proxy.all if apple.matches(d)})
    report("douyin / tiktok shared suffix", domains("douyin").suffix & domains("tiktok").suffix)
    report("gits / cn", domains("gits").all & cn.all)
    report("media / ai", (domains("media").all & domains("ai").all) - {"byteoversea.com"})
    report("ecommerce / AWS", domains("ecommerce").all & Domains("download/surge/AWS.list").all)
    report("private / Apple IP", {v for k, v, _ in entries("meta/private.list")
                                  if k == "IP-CIDR" and v.startswith("17.")})
    for name in ("proxy", "gfw"):
        keywords = {v for k, v, _ in entries(f"meta/{name}.list") if k == "DOMAIN-KEYWORD"}
        report(f"cn / {name} keyword", {f"{d} ({word})" for word in keywords
                                        for d in cn.all if word in d})
    for name, unwanted in {
        "gits": {"gitee.com", "gitee.io", "giteeusercontent.com", "gitcode.com", "coding.net"},
        "media": OTHER_BYTE_PRODUCTS | {"shanghaidisneyresort.com", "shopdisney.com"},
        "ecommerce": NON_RETAIL,
    }.items():
        group = domains(name)
        report(f"{name} unexpected matches", {d for d in unwanted if group.matches(d)})


if __name__ == "__main__":
    {"filter": filter_services, "proxy": filter_proxy, "audit": audit}[sys.argv[1]]()
